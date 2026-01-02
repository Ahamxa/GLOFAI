import warnings
warnings.filterwarnings("ignore", category=UserWarning)

from datetime import datetime
from pathlib import Path
from typing import Tuple

import numpy as np
import rioxarray as rxr  # noqa: F401 (imported for side effects and type)
import xarray as xr
from shapely.geometry import box
import geopandas as gpd
from rasterio.features import shapes
from rasterio.enums import Resampling
from pystac_client import Client
import stackstac
from .utils import RegionPaths, load_boundary, ensure_dirs, slugify, WGS84


SENTINEL_STAC = "https://earth-search.aws.element84.com/v1"  # public STAC for Sentinel-2 L2A


def search_s2_items(
    bbox: Tuple[float, float, float, float],
    start: str = "2024-06-01",
    end: str = "2025-09-01",
    max_cloud: int = 20,
    limit: int = 6,
):
    """Search Sentinel-2 L2A scenes over bbox/time range with cloud filter."""
    client = Client.open(SENTINEL_STAC)
    query = {
        "eo:cloud_cover": {"lt": max_cloud},
        "platform": {"in": ["sentinel-2a", "sentinel-2b"]},
    }
    items = client.search(
        collections=["sentinel-2-l2a"],
        bbox=bbox,
        datetime=f"{start}/{end}",
        query=query,
        limit=limit,
    ).get_all_items()
    return list(items)


def load_stack_and_compute_ndwi(items, bbox, resolution=10) -> xr.DataArray:
    """Load S2 bands (green=B03, nir=B08) and compute NDWI=(G-NIR)/(G+NIR)"""
    if not items:
        raise RuntimeError("No Sentinel-2 items found for the given query.")
    minx, miny, maxx, maxy = bbox
    clip_geom = gpd.GeoDataFrame(geometry=[box(minx, miny, maxx, maxy)], crs=WGS84)  # noqa: F841
    da = stackstac.stack(
        items,
        assets=["B03", "B08"],  # green & NIR
        chunks={"time": 1, "x": 2048, "y": 2048},
        resolution=resolution,
        bounds=bbox,
    ).where(lambda x: x != 0)  # treat 0 as nodata
    green = da.sel(band="B03").astype("float32")
    nir = da.sel(band="B08").astype("float32")
    ndwi = (green - nir) / (green + nir)
    ndwi = ndwi.clip(min=-1.0, max=1.0)
    ndwi_median = ndwi.median(dim="time", skipna=True)
    ndwi_median = ndwi_median.rio.write_crs(WGS84, inplace=True)
    return ndwi_median


def save_ndwi_and_water(
    ndwi: xr.DataArray,
    out_ndwi_tif: Path,
    out_water_geojson: Path,
    water_thresh: float = 0.2,
    min_pixels: int = 100,
):
    """Save NDWI GeoTIFF and polygonized water mask to GeoJSON."""
    out_ndwi_tif.parent.mkdir(parents=True, exist_ok=True)
    out_water_geojson.parent.mkdir(parents=True, exist_ok=True)

    # Save NDWI GeoTIFF
    ndwi = ndwi.rio.reproject(WGS84, resampling=Resampling.bilinear)
    ndwi.rio.to_raster(out_ndwi_tif, compress="deflate")

    # Create water mask
    mask = (ndwi.data > water_thresh) & np.isfinite(ndwi.data)
    mask = mask.astype("uint8")

    transform = ndwi.rio.transform()
    shapes_gen = shapes(mask, transform=transform)
    geoms = []
    for geom, val in shapes_gen:
        if val == 1:
            geoms.append(geom)

    if not geoms:
        gpd.GeoDataFrame(geometry=[], crs=WGS84).to_file(out_water_geojson, driver="GeoJSON")
        return 0

    gdf = gpd.GeoDataFrame.from_features(geoms, crs=WGS84)
    # Remove tiny polygons
    gdf["area_m2"] = gdf.to_crs(3857).area
    gdf = gdf[gdf["area_m2"] >= min_pixels * (10 * 10)]  # ~min_pixels at 10m resolution
    gdf.drop(columns=["area_m2"], inplace=True, errors="ignore")

    if len(gdf) == 0:
        gpd.GeoDataFrame(geometry=[], crs=WGS84).to_file(out_water_geojson, driver="GeoJSON")
        return 0

    gdf.to_file(out_water_geojson, driver="GeoJSON")
    return len(gdf)


def run_satellite_ndwi(
    project_root: Path,
    region_name: str,
    time_start: str = "2024-06-01",
    time_end: str = "2025-09-01",
    max_cloud: int = 20,
    water_thresh: float = 0.2,
):
    """Main entry: compute NDWI composite and water polygons for region boundary."""
    region_slug = slugify(region_name)
    paths = RegionPaths(project_root, region_slug)
    ensure_dirs(paths)

    boundary = load_boundary(paths.gpkg)
    bbox = tuple(boundary.total_bounds)  # (minx, miny, maxx, maxy)

    items = search_s2_items(
        bbox=bbox,
        start=time_start,
        end=time_end,
        max_cloud=max_cloud,
        limit=8,
    )
    ndwi = load_stack_and_compute_ndwi(items, bbox, resolution=10)

    stamp = datetime.utcnow().strftime("%Y%m%d")
    out_ndwi_tif = paths.satellite_dir / f"ndwi_{stamp}.tif"
    out_water_geojson = paths.satellite_dir / f"water_{stamp}.geojson"

    count = save_ndwi_and_water(
        ndwi, out_ndwi_tif, out_water_geojson, water_thresh=water_thresh
    )

    return {
        "region": region_name,
        "region_slug": region_slug,
        "bbox": bbox,
        "ndwi_tif": str(out_ndwi_tif),
        "water_geojson": str(out_water_geojson),
        "water_polygons": int(count),
        "time_start": time_start,
        "time_end": time_end,
        "max_cloud": max_cloud,
        "water_thresh": water_thresh,
    }