from __future__ import annotations
import geopandas as gpd

def to_wgs84(g: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    if g.crs is None:
        g = g.set_crs("EPSG:4326", allow_override=True)
    return g.to_crs("EPSG:4326")

def auto_utm_from_boundary(boundary_wgs84: gpd.GeoDataFrame) -> str:
    c = boundary_wgs84.to_crs("EPSG:4326").geometry.iloc[0].centroid
    lon, lat = c.x, c.y
    zone = int((lon + 180) // 6) + 1
    epsg = 32600 + zone if lat >= 0 else 32700 + zone
    return f"EPSG:{epsg}"
