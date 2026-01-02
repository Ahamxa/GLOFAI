import os, sys, yaml, pathlib, logging, numpy as np, pandas as pd
import geopandas as gpd
import rasterio
from rasterio.mask import mask
from rasterstats import zonal_stats

ROOT = pathlib.Path(__file__).resolve().parents[1]
CFG = yaml.safe_load(open(ROOT / "config.yaml", "r"))

REGION = os.getenv("REGION_NAME") or CFG.get("region_name") or (CFG.get("regions") or [None])[0]
if not REGION:
    print("No region specified. Set REGION_NAME env or config.")
    sys.exit(1)
SLUG = os.getenv("REGION_SLUG") or REGION.lower().replace(",", "").replace(" ", "-")

OUT = ROOT / "data" / "processed" / SLUG
GPKG = OUT / "gilgit.gpkg"
DEM_PATH = OUT / "dem.tif"
SLOPE_TIF = OUT / "slope_deg.tif"

CRS_WGS84 = CFG.get("crs", "EPSG:4326")
BUF_RIVER_M = CFG.get("buffers", {}).get("river_m", 500)
BUF_ROAD_M  = CFG.get("buffers", {}).get("road_m", 300)
SLOPE_TH    = float(CFG.get("risk_thresholds", {}).get("slope_deg_high", 30))

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
log = logging.getLogger(f"hazards:{SLUG}")

def auto_utm(boundary_wgs):
    c = boundary_wgs.to_crs("EPSG:4326").geometry.iloc[0].centroid
    lon, lat = c.x, c.y
    zone = int((lon + 180) // 6) + 1
    epsg = 32600 + zone if lat >= 0 else 32700 + zone
    return f"EPSG:{epsg}"

def read_layer(layer):
    try:
        g = gpd.read_file(GPKG, layer=layer)
    except Exception as e:
        log.error(f"Failed to read '{layer}': {e}")
        sys.exit(1)
    if g.crs is None:
        g = g.set_crs(CRS_WGS84, allow_override=True)
    return g.to_crs(CRS_WGS84)

def compute_slope():
    if not DEM_PATH.exists():
        log.error(f"DEM not found for {SLUG}: {DEM_PATH}")
        sys.exit(1)
    with rasterio.open(DEM_PATH) as src:
        dem = src.read(1, masked=True).astype("float32")
        dx = src.transform.a
        dy = -src.transform.e
        dem_filled = np.where(np.ma.getmaskarray(dem), np.nan, dem)
        gy, gx = np.gradient(dem_filled, dy, dx)
        slope = np.rad2deg(np.arctan(np.hypot(gx, gy)))
        slope = np.where(np.isnan(slope), 0, slope).astype("float32")
        profile = src.profile
        profile.update(dtype="float32", nodata=None)
    with rasterio.open(SLOPE_TIF, "w", **profile) as dst:
        dst.write(slope, 1)
    log.info(f"[{SLUG}] ✔ slope raster written: {SLOPE_TIF}")

def main():
    boundary = read_layer("boundary")
    water    = read_layer("waterways")
    roads    = read_layer("roads")
    places   = read_layer("places")

    compute_slope()

    # Auto UTM or config override
    meter_crs = CFG.get("meter_crs") or auto_utm(boundary)
    boundary_m = boundary.to_crs(meter_crs)
    water_m    = water.to_crs(meter_crs)
    roads_m    = roads.to_crs(meter_crs)
    places_m   = places.to_crs(meter_crs)

    # Buffers
    if not water_m.empty:
        river_buf = gpd.GeoDataFrame(geometry=water_m.buffer(BUF_RIVER_M), crs=meter_crs)
        river_buf["type"] = "river_buffer"
    else:
        river_buf = gpd.GeoDataFrame({"type": [], "geometry": []}, geometry="geometry", crs=meter_crs)

    if not roads_m.empty:
        road_buf = gpd.GeoDataFrame(geometry=roads_m.buffer(BUF_ROAD_M), crs=meter_crs)
        road_buf["type"] = "road_buffer"
    else:
        road_buf = gpd.GeoDataFrame({"type": [], "geometry": []}, geometry="geometry", crs=meter_crs)

    risk_buffers_m = gpd.GeoDataFrame(pd.concat([river_buf, road_buf], ignore_index=True), geometry="geometry", crs=meter_crs)
    risk_buffers = risk_buffers_m.to_crs(CRS_WGS84)

    # Zonal stats (mean slope) with small buffer around points/centroids
    places_w = places.to_crs(CRS_WGS84).copy()
    try:
        with rasterio.open(SLOPE_TIF) as src:
            places_r = places_w.to_crs(src.crs)
            # 30 m-ish buffer in raster units (assume meters for common DEMs)
            places_buf = places_r.buffer(30)
            zs = zonal_stats(places_buf, SLOPE_TIF, stats="mean", nodata=None)
            places_w["slope_deg"] = [z["mean"] if z and z.get("mean") is not None else 0.0 for z in zs]
    except Exception as e:
        log.warning(f"Zonal stats failed: {e}")
        places_w["slope_deg"] = 0.0

    # in_river_buf flag
    if not river_buf.empty:
        try:
            j = gpd.sjoin(
                places_w[["geometry", "name", "place", "slope_deg"]],
                risk_buffers[risk_buffers["type"] == "river_buffer"][["geometry"]],
                how="left",
                predicate="intersects",
            )
            places_w["in_river_buf"] = ~j.index_right.isna()
        except Exception as e:
            log.warning(f"Spatial join failed: {e}")
            places_w["in_river_buf"] = False
    else:
        places_w["in_river_buf"] = False

    places_w["risk_flag"] = (places_w["slope_deg"] >= SLOPE_TH) | (places_w["in_river_buf"].fillna(False))

    # Save
    def keep(gdf, cols): return gdf[[*(c for c in cols if c in gdf.columns), "geometry"]]
    boundary.to_file(GPKG, layer="boundary", driver="GPKG")  # ensure consistent CRS
    keep(risk_buffers, ["type"]).to_file(GPKG, layer="risk_buffers", driver="GPKG")
    keep(places_w, ["name", "place", "slope_deg", "in_river_buf", "risk_flag"]).to_file(GPKG, layer="places_risk", driver="GPKG")

    log.info(f"[{SLUG}] ✔ hazards written to {GPKG}")

if __name__ == "__main__":
    main()
