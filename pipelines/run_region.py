# pipelines/run_region.py
from __future__ import annotations
import pathlib
import sys
import json
import numpy as np
import geopandas as gpd
import folium
import rasterio
from rasterstats import zonal_stats
from datetime import datetime

# Path setup
ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

from glofai.config import load_settings
from glofai.utils.log import get_logger
from glofai.utils.osm import fetch_boundary, fetch_layers
from glofai.utils.dem import ensure_dem_for_region
import glofai.hazards.landslide as landslide

# NEW IMPORT
try:
    from glofai.satellite.lakes import detect_lakes
    HAS_SAT = True
except ImportError as e:
    print(f"Satellite module missing: {e}")
    HAS_SAT = False

log = get_logger("run_region_v3")

def get_project_paths(region_slug):
    data_dir = ROOT / "data" / "processed" / region_slug
    maps_dir = ROOT / "maps" / region_slug
    data_dir.mkdir(parents=True, exist_ok=True)
    maps_dir.mkdir(parents=True, exist_ok=True)
    
    class Paths:
        gpkg = data_dir / "gilgit.gpkg"
        dem_tif = data_dir / "dem.tif"
        slope_tif = data_dir / "slope_deg.tif"
        stats_json = data_dir / "stats.json"
        map_html = maps_dir / "index.html"
    return Paths()

# ... (Keep compute_slope function from previous code) ...
def compute_slope(dem_path: pathlib.Path, out_tif: pathlib.Path):
    with rasterio.open(dem_path) as src:
        dem = src.read(1, masked=True).astype("float32")
        dx, dy = src.transform.a, -src.transform.e
        dem_filled = np.where(np.ma.getmaskarray(dem), np.nan, dem)
        gy, gx = np.gradient(dem_filled, dy, dx)
        slope = np.rad2deg(np.arctan(np.hypot(gx, gy)))
        slope = np.where(np.isnan(slope), 0, slope).astype("float32")
        profile = src.profile
        profile.update(dtype="float32", nodata=-9999)
    with rasterio.open(out_tif, "w", **profile) as dst:
        dst.write(slope, 1)

def main():
    st = load_settings()
    P = get_project_paths(st.region_slug)
    log.info(f"--- GLOF Analysis: {st.region_name} ---")

    # 1. Fetch Boundary
    boundary = fetch_boundary(st.region_name)
    if boundary.empty: return
    
    # Save Boundary
    boundary.to_file(P.gpkg, layer="boundary", driver="GPKG")

    # 2. IDENTIFY GLACIAL LAKES (New Priority Step)
    lakes = gpd.GeoDataFrame()
    if HAS_SAT:
        log.info("🛰️ Scanning for Glacial Lakes (Sentinel-2)...")
        try:
            lakes = detect_lakes(boundary)
            if not lakes.empty:
                lakes.to_file(P.gpkg, layer="glacial_lakes", driver="GPKG")
        except Exception as e:
            log.error(f"Lake detection failed: {e}")
    
    # 3. Fetch Infrastructure
    layers = fetch_layers(boundary)
    
    # 4. DEM & Slope
    ensure_dem_for_region(boundary, P.dem_tif, st.demtypes, st.opentopo_api_key, 30, 3, 5)
    compute_slope(P.dem_tif, P.slope_tif)

    # 5. Risk Analysis (Simplified for brevity - focuses on Lakes now)
    infra = layers["critical_infra"]
    
    # Calculate Dist to Nearest Lake (GLOF Risk)
    metric_crs = 32643
    if not infra.empty and not lakes.empty:
        infra_metric = infra.to_crs(metric_crs)
        lakes_metric = lakes.to_crs(metric_crs)
        
        # Distance to nearest lake
        infra_metric["dist_lake_km"] = infra_metric.geometry.apply(
            lambda g: lakes_metric.distance(g).min() / 1000
        )
        
        # Flag High Risk: < 5km from a glacial lake
        infra_metric["glof_risk"] = infra_metric["dist_lake_km"] < 5.0
        
        final_gdf = infra_metric.to_crs(4326)
        final_gdf.to_file(P.gpkg, layer="risk_assessment", driver="GPKG")
    else:
        final_gdf = infra

    # 6. Map Generation
    c = boundary.union_all().centroid
    m = folium.Map(location=[c.y, c.x], zoom_start=10, tiles="CartoDB positron")
    
    # Add LAKES Layer
    if not lakes.empty:
        folium.GeoJson(
            lakes,
            name="Glacial Lakes (Detected)",
            style_function=lambda x: {"color": "#0ea5e9", "fillColor": "#38bdf8", "fillOpacity": 0.6},
            tooltip=folium.GeoJsonTooltip(fields=["area_km2"], aliases=["Area (km²):"])
        ).add_to(m)

    # Add Settlements
    if not final_gdf.empty and "glof_risk" in final_gdf.columns:
        for _, row in final_gdf.iterrows():
            color = "#dc2626" if row["glof_risk"] else "#16a34a"
            folium.CircleMarker(
                [row.geometry.y, row.geometry.x],
                radius=4, color=color, fill=True,
                popup=f"{row['name']}<br>Dist to Lake: {row.get('dist_lake_km',0):.1f}km"
            ).add_to(m)
            
    folium.LayerControl().add_to(m)
    m.save(P.map_html)
    
    # 7. Stats
    stats = {
        "lakes_found": len(lakes),
        "total_lake_area_km2": round(lakes["area_km2"].sum(), 2) if not lakes.empty else 0
    }
    with open(P.stats_json, "w") as f:
        json.dump(stats, f)
        
    log.info(f"✔ Analysis Complete. Found {len(lakes)} lakes.")

if __name__ == "__main__":
    main()