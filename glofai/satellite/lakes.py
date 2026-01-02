# glofai/satellite/lakes.py
import pystac_client
import planetary_computer
import odc.stac
import numpy as np
import xarray as xr
import geopandas as gpd
import rasterio.features
from shapely.geometry import shape
from affine import Affine  # Used for manual math fallback
from ..utils.log import get_logger

log = get_logger("satellite_lakes")

def fetch_sentinel_image(bbox, time_range="2024-06-01/2024-09-30", cloud_cover=50):
    """
    Downloads the least cloudy Sentinel-2 image.
    Forces EPSG:3857 (Web Mercator) for reliable coordinate math.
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
            log.warning(f"No imagery found (<{cloud_cover}% clouds).")
            return None

        items.sort(key=lambda x: x.properties["eo:cloud_cover"])
        best_item = items[0]
        log.info(f"Acquired Image: {best_item.datetime} (Cloud: {best_item.properties['eo:cloud_cover']}%)")

        # Load Data
        # CRITICAL: We force crs="EPSG:3857" so we know exactly what projection we get
        data = odc.stac.stac_load(
            [best_item],
            bands=["B03", "B08"],
            bbox=bbox,
            crs="EPSG:3857", 
            resolution=20, 
            chunks={}
        )
        return data.isel(time=0)
    except Exception as e:
        log.error(f"Satellite Connection Failed: {e}")
        return None

def detect_lakes(boundary_gdf):
    """
    Detects glacial lakes. Uses manual coordinate math to avoid library errors.
    """
    # 1. Get Bounding Box
    bbox = boundary_gdf.to_crs(4326).total_bounds
    
    # 2. Fetch Imagery
    ds = fetch_sentinel_image(bbox)
    if ds is None:
        return gpd.GeoDataFrame()

    # 3. Calculate NDWI
    green = ds["B03"].astype("float32")
    nir = ds["B08"].astype("float32")
    ndwi = (green - nir) / (green + nir + 1e-6)
    
    water_mask = (ndwi > 0.1).values.astype("uint8")

    # 4. ROBUST GEOMETRY EXTRACTION (No .geobox dependency)
    # We calculate the Affine Transform manually from the X/Y arrays
    try:
        # Try the easy way first
        import odc.geo.xr
        transform = ds.geobox.transform
        crs = ds.geobox.crs
    except (ImportError, AttributeError):
        # Fallback: Manual Math
        # Calculate resolution
        x_res = float(ds.x[1] - ds.x[0])
        y_res = float(ds.y[1] - ds.y[0])
        
        # Calculate top-left corner (Rasterio uses top-left, not center)
        west = float(ds.x[0]) - (x_res / 2)
        north = float(ds.y[0]) - (y_res / 2)
        
        transform = Affine.translation(west, north) * Affine.scale(x_res, y_res)
        crs = "EPSG:3857" # We forced this in fetch_sentinel_image

    # 5. Vectorize
    shapes = rasterio.features.shapes(water_mask, transform=transform)
    
    polygons = []
    for geom, val in shapes:
        if val == 1: # Water
            polygons.append(shape(geom))

    if not polygons:
        return gpd.GeoDataFrame()

    # 6. Create GeoDataFrame
    lake_gdf = gpd.GeoDataFrame({"geometry": polygons}, crs=crs)
    
    # 7. Filter
    # EPSG:3857 is not area-preserving, project to UTM 43N for area calc
    lake_gdf = lake_gdf.to_crs(32643) 
    lake_gdf["area_km2"] = lake_gdf.area / 1e6
    
    large_lakes = lake_gdf[lake_gdf["area_km2"] > 0.05].copy()
    
    log.info(f"Detected {len(large_lakes)} significant water bodies.")
    
    return large_lakes.to_crs(4326)