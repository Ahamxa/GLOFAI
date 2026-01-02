import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Tuple, Optional

import geopandas as gpd

WGS84 = "EPSG:4326"


@dataclass
class RegionPaths:
    base: Path
    region_slug: str

    @property
    def processed(self) -> Path:
        return self.base / "data" / "processed" / self.region_slug

    @property
    def satellite_dir(self) -> Path:
        return self.processed / "satellite"

    @property
    def gpkg(self) -> Path:
        return self.processed / "gilgit.gpkg"

    @property
    def maps_dir(self) -> Path:
        return self.base / "maps" / self.region_slug


def slugify(name: str) -> str:
    return (
        name.lower()
        .replace(",", "")
        .replace("(", "")
        .replace(")", "")
        .replace("/", "-")
        .replace("&", "and")
        .replace(" ", "-")
    )


def load_boundary(gpkg: Path, layer: str = "boundary") -> gpd.GeoDataFrame:
    if not gpkg.exists():
        raise FileNotFoundError(f"Boundary GeoPackage not found: {gpkg}")
    gdf = gpd.read_file(gpkg, layer=layer)
    if gdf.crs is None:
        gdf = gdf.set_crs(WGS84)
    else:
        gdf = gdf.to_crs(WGS84)
    return gdf


def boundary_bbox(boundary: gpd.GeoDataFrame) -> Tuple[float, float, float, float]:
    minx, miny, maxx, maxy = boundary.total_bounds
    return (minx, miny, maxx, maxy)


def ensure_dirs(paths: RegionPaths) -> None:
    paths.satellite_dir.mkdir(parents=True, exist_ok=True)
    paths.maps_dir.mkdir(parents=True, exist_ok=True)