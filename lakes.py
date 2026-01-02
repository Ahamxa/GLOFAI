# glofai/satellite/lakes.py
import pystac_client
import planetary_computer
import odc.stac
import odc.geo.xr  # <--- CRITICAL FIX: Activates the .geobox attribute
import numpy as np
import xarray as xr
import geopandas as gpd
from shapely.geometry import shape
import rasterio.features
from ..utils.log import get_logger

log = get_logger("satellite_lakes")

# FIX: Increased cloud_cover to 50% to ensure we find an image in the mountains
def fetch_sentinel_image(bbox, time_range="2024-06-01/2024-09-30", cloud_cover=50):
    """
    Downloads the least cloudy Sentinel-2 image for the region.
    """
    log.info("Contacting Microsoft Planetary Computer...")
    try:
        catalog = pystac_client.Client.open(
            "https://planetarycomputer.microsoft.com/api/stac/v1",
            modifier=planetary_computer.sign_inplace,
        )

        search = catalog.search(
            collections=["sentinel-2-l2a"],
            bbox=bbox,
            datetime=time_range,
            query={"eo:cloud_cover": {"lt": cloud_cover}},
        )

        items = list(search.item_collection())
        if not items:
            log.warning(f"No imagery found with <{cloud_cover}% clouds. Try increasing limit.")
            return None

        # Sort by least cloudy to get the best possible image
        items.sort(key=lambda x: x.properties["eo:cloud_cover"])
        best_item = items[0]
        log.info(f"Acquired Image: {best_item.datetime} (Cloud: {best_item.properties['eo:cloud_cover']}%)")

        # Load Green (B03) and NIR (B08) bands for NDWI
        data = odc.stac.stac_load(
            [best_item],
            bands=["B03", "B08"],
            bbox=bbox,
            resolution=20, # 20m resolution is sufficient and faster
            chunks={}
        )
        return data.isel(time=0)
    except Exception as e:
        log.error(f"Satellite Connection Failed: {e}")
        return None

def detect_lakes(boundary_gdf):
    """
    Main function to detect glacial lakes within a boundary.
    Returns a GeoDataFrame of lakes.
    """
    # 1. Get Bounding Box
    bbox = boundary_gdf.to_crs(4326).total_bounds
    
    # 2. Fetch Imagery
    ds = fetch_sentinel_image(bbox)
    if ds is None:
        return gpd.GeoDataFrame()

    # 3. Calculate NDWI (Normalized Difference Water Index)
    # (Green - NIR) / (Green + NIR)
    green = ds["B03"].astype("float32")
    nir = ds["B08"].astype("float32")
    
    # Avoid division by zero
    ndwi = (green - nir) / (green + nir + 1e-6)
    
    # 4. Thresholding (Water > 0.1 is usually a safe bet for glacial lakes)
    water_mask = (ndwi > 0.1).values.astype("uint8")

    # 5. Vectorize (Raster -> Polygons)
    # The .geobox attribute now works thanks to 'import odc.geo.xr'
    shapes = rasterio.features.shapes(water_mask, transform=ds.geobox.transform)
    
    polygons = []
    for geom, val in shapes:
        if val == 1: # If it is water
            polygons.append(shape(geom))

    if not polygons:
        return gpd.GeoDataFrame()

    # 6. Create GeoDataFrame
    lake_gdf = gpd.GeoDataFrame({"geometry": polygons}, crs=ds.geobox.crs)
    
    # 7. Filter Noise (Tiny puddles)
    # Reproject to UTM (Metric) to calculate area in m²
    lake_gdf = lake_gdf.to_crs(32643) 
    lake_gdf["area_km2"] = lake_gdf.area / 1e6
    
    # Filter: Keep lakes larger than 0.05 km² (5 hectares)
    large_lakes = lake_gdf[lake_gdf["area_km2"] > 0.05].copy()
    
    log.info(f"Detected {len(large_lakes)} significant water bodies.")
    
    return large_lakes.to_crs(4326) # Return in WGS84