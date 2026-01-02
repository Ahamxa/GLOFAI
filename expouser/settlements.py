from __future__ import annotations
import osmnx as ox
import geopandas as gpd

ox.settings.use_cache = True
ox.settings.timeout = 180
ox.settings.log_console = False
ox.settings.requests_headers = {"User-Agent": "GLOFAI/1.0 (contact: you@example.com)"}

def fetch(boundary_wgs84: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    poly = boundary_wgs84.unary_union
    g = ox.features_from_polygon(poly, {"place": ["town","village","hamlet"]})
    if g.crs is None: g = g.set_crs("EPSG:4326", allow_override=True)
    g = g.to_crs("EPSG:4326")
    cols = [c for c in g.columns if c in {"name","place","geometry"}]
    return g[cols]
