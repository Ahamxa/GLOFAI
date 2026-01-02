import os, sys, time, yaml, logging, pathlib
import geopandas as gpd
import osmnx as ox

ROOT = pathlib.Path(__file__).resolve().parents[1]
CFG = yaml.safe_load(open(ROOT / "config.yaml", "r"))

# Region selection (env → config.region_name → config.regions[0])
REGION = os.getenv("REGION_NAME") or CFG.get("region_name") or (CFG.get("regions") or [None])[0]
if not REGION:
    print("No region specified. Set REGION_NAME env or config.region_name/regions.")
    sys.exit(1)
SLUG = os.getenv("REGION_SLUG") or REGION.lower().replace(",", "").replace(" ", "-")

OUT = ROOT / "data" / "processed" / SLUG
RAW = ROOT / "data" / "raw" / SLUG
OUT.mkdir(parents=True, exist_ok=True); RAW.mkdir(parents=True, exist_ok=True)
GPKG = OUT / "gilgit.gpkg"

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
log = logging.getLogger("fetch_osm")

# OSMnx settings (robust)
ox.settings.use_cache = True
ox.settings.timeout = 180
ox.settings.log_console = False
ox.settings.requests_headers = {"User-Agent": "GLOFAI/1.0 (contact: you@example.com)"}

CRS_WGS84 = CFG.get("crs", "EPSG:4326")

def overpass_with_retry(polygon, tags, tries=4, wait=10):
    last_err = None
    for i in range(1, tries + 1):
        try:
            g = ox.features_from_polygon(polygon, tags=tags)
            return g
        except Exception as e:
            last_err = e
            log.warning(f"Overpass error (attempt {i}/{tries}): {e}")
            time.sleep(wait)
    raise last_err

def main():
    log.info(f"[{SLUG}] Region: {REGION}")

    # 1) Boundary via geocode
    try:
        boundary = ox.geocode_to_gdf(REGION)
    except Exception as e:
        log.error(f"Geocoding failed: {e}")
        sys.exit(1)
    if boundary.empty:
        log.error("Boundary lookup returned empty GeoDataFrame.")
        sys.exit(1)
    boundary = boundary.set_crs(CRS_WGS84, allow_override=True).to_crs(CRS_WGS84)
    boundary_geom = boundary.unary_union  # deprecated but stable across versions

    # 2) Layers
    log.info("Downloading waterways…")
    water = overpass_with_retry(boundary_geom, {"waterway": True})
    log.info(f"Waterways: {len(water)}")

    log.info("Downloading roads…")
    roads = overpass_with_retry(boundary_geom, {"highway": True})
    log.info(f"Roads: {len(roads)}")

    log.info("Downloading settlements…")
    places = overpass_with_retry(boundary_geom, {"place": ["town", "village", "hamlet"]})
    log.info(f"Places: {len(places)}")

    for df in (water, roads, places):
        if df.crs is None:
            df.set_crs(CRS_WGS84, inplace=True, allow_override=True)
        df.to_crs(CRS_WGS84, inplace=True)

    def keep_cols(gdf, extra):
        return gdf[[c for c in gdf.columns if c in {"geometry", "name"} | set(extra)]]

    water = keep_cols(water, ["waterway"])
    roads = keep_cols(roads, ["highway"])
    places = keep_cols(places, ["place"])

    # 3) Save to GeoPackage
    boundary.to_file(GPKG, layer="boundary", driver="GPKG")
    water.to_file(GPKG, layer="waterways", driver="GPKG")
    roads.to_file(GPKG, layer="roads", driver="GPKG")
    places.to_file(GPKG, layer="places", driver="GPKG")

    log.info(f"[{SLUG}] Done: {GPKG}")

if __name__ == "__main__":
    main()
