from __future__ import annotations
import geopandas as gpd
import pandas as pd
import rasterio
from rasterstats import zonal_stats

def intersect_points_with_polygons(
    points: gpd.GeoDataFrame,
    polygons: gpd.GeoDataFrame,
    hazard_field: str = "hazard",
    reducer: str = "max",  # "max" | "min" | "first" | "sum" | "mean" | "median"
) -> gpd.GeoDataFrame:
    """
    Tag each point with:
      - in_hazard: True if it intersects ≥1 hazard polygon
      - <hazard_field>: aggregated hazard value across overlaps (default: max)

    Robust to overlapping polygons and GeoPandas versions by grouping on the LEFT index.
    """
    # Empty guard
    if points is None or len(points) == 0:
        out = points.copy()
        out["in_hazard"] = False
        out[hazard_field] = pd.Series([None] * len(out), index=out.index)
        return out

    if points.crs is None:
        raise ValueError("points GeoDataFrame has no CRS")
    if polygons.crs is None:
        raise ValueError("polygons GeoDataFrame has no CRS")

    # Align CRS
    if not points.crs.equals(polygons.crs):
        polygons = polygons.to_crs(points.crs)

    # Ensure hazard column exists on polygons (fallback = 1)
    if hazard_field not in polygons.columns:
        polygons = polygons.copy()
        polygons[hazard_field] = 1

    # Keep minimal columns on polygons
    pg = polygons[[hazard_field, "geometry"]].copy()

    # Spatial join; produces multiple rows per point if polygons overlap.
    # NOTE: The join preserves the LEFT index (points.index), so we can group by level=0.
    j = gpd.sjoin(points, pg, how="left", predicate="intersects")

    # Choose reducer
    if reducer not in {"max", "min", "first", "sum", "mean", "median"}:
        reducer = "max"

    # Reduce to one row per original point index
    reduced = (
        j.groupby(level=0)  # group by the left (points) index directly
         .agg({
             "index_right": lambda s: s.notna().any(),  # any hit → True
             hazard_field: reducer,                     # aggregate hazard
         })
         .rename(columns={"index_right": "in_hazard"})
    )

    # Build output aligned to original points index
    out = points.copy()
    out["in_hazard"] = reduced["in_hazard"].reindex(out.index).fillna(False).astype(bool)
    out[hazard_field] = reduced[hazard_field].reindex(out.index)

    return out
