import os, io, sys, time, zipfile, yaml, pathlib, logging, requests
import geopandas as gpd
import rasterio
from rasterio.mask import mask

ROOT = pathlib.Path(__file__).resolve().parents[1]
CFG = yaml.safe_load(open(ROOT / "config.yaml", "r"))

REGION = os.getenv("REGION_NAME") or CFG.get("region_name") or (CFG.get("regions") or [None])[0]
if not REGION:
    print("No region specified. Set REGION_NAME env or config.")
    sys.exit(1)
SLUG = os.getenv("REGION_SLUG") or REGION.lower().replace(",", "").replace(" ", "-")

OUT = ROOT / "data" / "processed" / SLUG
OUT.mkdir(parents=True, exist_ok=True)
GPKG = OUT / "gilgit.gpkg"
DEM_TIF = OUT / "dem.tif"

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
log = logging.getLogger("fetch_dem")

DEM_CONF = CFG.get("dem", {}) or {}
DEM_TYPES = DEM_CONF.get("demtypes", ["COP30", "SRTMGL1_E", "SRTMGL1"])
API_BASE = "https://portal.opentopography.org/API/globaldem"
TIMEOUT = DEM_CONF.get("timeout_sec", 180)
RETRIES = DEM_CONF.get("retries", 3)
SLEEP = DEM_CONF.get("retry_sleep_sec", 5)
API_KEY = DEM_CONF.get("api_key") or os.getenv("OPENTOPO_API_KEY") or os.getenv("OPENTOPOTOKEN")

def read_boundary():
    if not GPKG.exists():
        log.error(f"Missing {GPKG}. Run fetch_osm.py for {SLUG} first.")
        sys.exit(1)
    g = gpd.read_file(GPKG, layer="boundary")
    if g.empty:
        log.error("Boundary layer is empty.")
        sys.exit(1)
    return g.to_crs("EPSG:4326")

def bbox(g):
    minx, miny, maxx, maxy = g.total_bounds
    pad = 0.01
    return (minx - pad, miny - pad, maxx + pad, maxy + pad)

def normalize_to_tif_bytes(raw: bytes) -> io.BytesIO:
    if len(raw) >= 2 and raw[:2] == b"PK":  # zip
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            names = [n for n in zf.namelist() if n.lower().endswith((".tif", ".tiff"))]
            if not names:
                raise RuntimeError("ZIP has no .tif")
            with zf.open(names[0]) as f:
                return io.BytesIO(f.read())
    return io.BytesIO(raw)

def get_dem_bytes(demtype, bb):
    if not API_KEY:
        raise RuntimeError("OpenTopography API key missing. Set in config.yaml or OPENTOPO_API_KEY env var.")
    west, south, east, north = bb
    params = {
        "demtype": demtype, "south": f"{south:.6f}", "north": f"{north:.6f}",
        "west": f"{west:.6f}", "east": f"{east:.6f}", "outputFormat": "GTiff", "API_Key": API_KEY
    }
    last = None
    for i in range(1, RETRIES + 1):
        try:
            log.info(f"[{SLUG}] Request DEM {demtype} (try {i}/{RETRIES})")
            r = requests.get(API_BASE, params=params, stream=True, timeout=TIMEOUT)
            if r.status_code != 200:
                raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
            tif = normalize_to_tif_bytes(r.content)
            # sanity open
            with rasterio.MemoryFile(tif.getvalue()) as mem:
                with mem.open() as src:
                    _ = src.meta
            return tif
        except Exception as e:
            last = e
            log.warning(f"DEM error {demtype}: {e}")
            if i < RETRIES:
                time.sleep(SLEEP)
    raise last

def clip_to_boundary(tif_bytes: io.BytesIO, boundary: gpd.GeoDataFrame, out_path: pathlib.Path):
    with rasterio.MemoryFile(tif_bytes.getvalue()) as mem:
        with mem.open() as src:
            shapes = [geom for geom in boundary.to_crs(src.crs).geometry]
            arr, transform = mask(src, shapes=shapes, crop=True)
            meta = src.meta.copy()
            meta.update({"height": arr.shape[1], "width": arr.shape[2], "transform": transform})
            with rasterio.open(out_path, "w", **meta) as dst:
                dst.write(arr)
    log.info(f"[{SLUG}] ✔ DEM saved: {out_path}")

def main():
    b = read_boundary()
    bb = bbox(b)

    last = None
    for demtype in DEM_TYPES:
        try:
            tif = get_dem_bytes(demtype, bb)
            clip_to_boundary(tif, b, DEM_TIF)
            log.info(f"[{SLUG}] ✔ DEM source: {demtype}")
            break
        except Exception as e:
            last = e
            log.warning(f"[{SLUG}] DEM failed for {demtype}: {e}")
    else:
        log.error(f"[{SLUG}] All DEM sources failed.")
        raise SystemExit(last)

if __name__ == "__main__":
    main()
