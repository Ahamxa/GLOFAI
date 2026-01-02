from __future__ import annotations
import io, time, zipfile, requests, pathlib
import geopandas as gpd
import rasterio
from rasterio.mask import mask

from .log import get_logger

log = get_logger("utils_dem")
API_BASE = "https://portal.opentopography.org/API/globaldem"

def _bbox_wgs84(g: gpd.GeoDataFrame, pad=0.01):
    minx, miny, maxx, maxy = g.total_bounds
    return (minx - pad, miny - pad, maxx + pad, maxy + pad)

def _normalize_to_tif_bytes(raw: bytes) -> io.BytesIO:
    if raw[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            names = [n for n in zf.namelist() if n.lower().endswith((".tif",".tiff"))]
            if not names:
                raise RuntimeError("ZIP contained no .tif")
            with zf.open(names[0]) as f:
                return io.BytesIO(f.read())
    return io.BytesIO(raw)

def download_dem_bytes(demtype: str, bbox, api_key: str, timeout: int, retries: int, sleep_s: int) -> io.BytesIO:
    west, south, east, north = bbox
    params = {
        "demtype": demtype, "south": f"{south:.6f}", "north": f"{north:.6f}",
        "west": f"{west:.6f}",  "east": f"{east:.6f}",
        "outputFormat": "GTiff", "API_Key": api_key,
    }
    last = None
    for i in range(1, retries+1):
        try:
            log.info(f"Request DEM {demtype} (try {i}/{retries})")
            r = requests.get(API_BASE, params=params, stream=True, timeout=timeout)
            if r.status_code != 200:
                raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
            tif = _normalize_to_tif_bytes(r.content)
            # sanity open
            with rasterio.MemoryFile(tif.getvalue()) as mem:
                with mem.open() as src: _ = src.meta
            return tif
        except Exception as e:
            last = e
            log.warning(f"DEM {demtype} error: {e}")
            if i < retries: time.sleep(sleep_s)
    raise last

def clip_dem_to_boundary(tif_bytes: io.BytesIO, boundary_wgs84: gpd.GeoDataFrame, out_path: pathlib.Path):
    with rasterio.MemoryFile(tif_bytes.getvalue()) as mem:
        with mem.open() as src:
            shapes = [geom for geom in boundary_wgs84.to_crs(src.crs).geometry]
            arr, transform = mask(src, shapes=shapes, crop=True)
            meta = src.meta.copy()
            meta.update({"height": arr.shape[1], "width": arr.shape[2], "transform": transform})
            with rasterio.open(out_path, "w", **meta) as dst:
                dst.write(arr)

def ensure_dem_for_region(boundary_wgs84: gpd.GeoDataFrame, out_path: pathlib.Path,
                          demtypes: list[str], api_key: str, timeout:int, retries:int, sleep_s:int):
    bbox = _bbox_wgs84(boundary_wgs84)
    last = None
    for dt in demtypes:
        try:
            tif = download_dem_bytes(dt, bbox, api_key, timeout, retries, sleep_s)
            clip_dem_to_boundary(tif, boundary_wgs84, out_path)
            log.info(f"✔ DEM saved: {out_path}  (source={dt})")
            return
        except Exception as e:
            last = e
    raise SystemExit(last or RuntimeError("DEM download failed"))
