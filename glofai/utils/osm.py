# glofai/utils/osm.py
import geopandas as gpd
import pandas as pd
import osmnx as ox
from shapely.geometry import Polygon, MultiPolygon
from .log import get_logger

log = get_logger("osm_fetcher")

def fetch_boundary(query_str: str) -> gpd.GeoDataFrame:
    log.info(f"Fetching boundary for: {query_str}")
    try:
        gdf = ox.geocode_to_gdf(query_str)
        return gdf
    except Exception as e:
        log.error(f"Failed to fetch boundary: {e}")
        return gpd.GeoDataFrame(crs="EPSG:4326", geometry=[])

def _clean_gdf(gdf):
    if gdf.empty: return gdf
    gdf = gdf.loc[:, ~gdf.columns.duplicated()]
    for col in gdf.columns:
        if col == "geometry": continue
        if gdf[col].apply(lambda x: isinstance(x, list)).any():
            gdf[col] = gdf[col].apply(lambda x: x[0] if isinstance(x, list) else x)
    return gdf

def fetch_layers(boundary_input):
    if isinstance(boundary_input, (gpd.GeoDataFrame, pd.DataFrame)):
        if boundary_input.empty:
            return {"waterways": gpd.GeoDataFrame(), "roads": gpd.GeoDataFrame(), "critical_infra": gpd.GeoDataFrame()}
        polygon = boundary_input.unary_union
    else:
        polygon = boundary_input

    log.info("Fetching environmental and infrastructure layers...")
    
    # Waterways
    try:
        water = ox.features_from_polygon(polygon, tags={"waterway": ["river", "stream", "canal"]})
        water = _clean_gdf(water)
        water = water[["geometry", "name", "waterway"]].copy() if "waterway" in water.columns else gpd.GeoDataFrame()
        if not water.empty:
            water = water[water.geometry.type.isin(["LineString", "MultiLineString"])]
    except Exception:
        water = gpd.GeoDataFrame()

    # Roads
    try:
        roads = ox.features_from_polygon(polygon, tags={"highway": ["trunk", "primary", "secondary", "bridge"]})
        roads = _clean_gdf(roads)
        roads = roads[["geometry", "name", "highway"]].copy() if "highway" in roads.columns else gpd.GeoDataFrame()
        if not roads.empty:
            roads = roads[roads.geometry.type.isin(["LineString", "MultiLineString"])]
    except Exception:
        roads = gpd.GeoDataFrame()

    # Infrastructure
    tags = {
        "amenity": ["hospital", "school", "clinic", "fire_station", "police", "place_of_worship"],
        "power": ["plant", "substation", "generator"],
        "man_made": ["bridge", "dam"],
        "place": ["village", "town", "hamlet"] 
    }
    
    try:
        infra = ox.features_from_polygon(polygon, tags=tags)
        infra = _clean_gdf(infra)
        
        for c in ["name", "amenity", "power", "man_made", "place"]:
            if c not in infra.columns: infra[c] = None
        
        def classify(row):
            if pd.notna(row.get("amenity")) and row.get("amenity") in ["hospital", "clinic"]: return "Health"
            if row.get("amenity") == "school": return "Education"
            if row.get("amenity") in ["fire_station", "police"]: return "Response"
            if pd.notna(row.get("power")): return "Energy"
            if row.get("man_made") == "bridge": return "Transport"
            if row.get("man_made") == "dam": return "Critical"
            return "Settlement"
            
        infra["category"] = infra.apply(classify, axis=1)
        
        # FIX: Project to UTM for accurate centroid, then back to WGS84
        infra["geometry"] = infra.to_crs(32643).centroid.to_crs(4326)
        infra = infra[["geometry", "name", "category", "amenity", "place"]]
        
    except Exception as e:
        log.warning(f"Infrastructure fetch failed: {e}")
        infra = gpd.GeoDataFrame()

    return {"waterways": water, "roads": roads, "critical_infra": infra}