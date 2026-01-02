# glofai/hazards/landslide.py
from __future__ import annotations
import pandas as pd
import geopandas as gpd
import rasterio
from rasterio import features
from shapely.geometry import shape

def _poly(mask_arr, transform, label, crs):
    geoms = [shape(g) for g, v in features.shapes(mask_arr.astype("uint8"), mask=mask_arr, transform=transform) if v == 1]
    if not geoms:
        return gpd.GeoDataFrame({"hazard": [], "geometry": []}, geometry="geometry", crs=crs)
    return gpd.GeoDataFrame({"hazard": [label]*len(geoms), "geometry": geoms}, geometry="geometry", crs=crs)

def run(slope_tif_path, boundary_wgs84: gpd.GeoDataFrame, thresholds=(30.0, 40.0)) -> gpd.GeoDataFrame:
    """
    Build landslide susceptibility polygons from slope raster.
    thresholds=(high, very_high) in degrees.
    Returns GeoDataFrame with 'hazard' values: 'landslide_high'/'landslide_very_high' in EPSG:4326.
    """
    with rasterio.open(slope_tif_path) as src:
        slope = src.read(1, masked=True).filled(0)
        tr, crs = src.transform, src.crs
        hi, vhi = thresholds
        g_hi  = _poly(slope >= hi,  tr, "landslide_high", crs)
        g_vhi = _poly(slope >= vhi, tr, "landslide_very_high", crs)

    frames = []
    if not g_hi.empty:
        frames.append(g_hi.to_crs("EPSG:4326").dissolve(by="hazard", as_index=False))
    if not g_vhi.empty:
        frames.append(g_vhi.to_crs("EPSG:4326").dissolve(by="hazard", as_index=False))

    if not frames:
        return gpd.GeoDataFrame(columns=["hazard","geometry"], geometry="geometry", crs="EPSG:4326")
    return gpd.GeoDataFrame(pd.concat(frames, ignore_index=True), geometry="geometry", crs="EPSG:4326")
