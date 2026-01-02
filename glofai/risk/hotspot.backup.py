from __future__ import annotations
import geopandas as gpd
import pandas as pd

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
    Handles overlapping polygons by reducing to a single record per point.
    """
    if points is None or len(points) == 0:
        out = points.copy()
        out["in_hazard"] = False
        out[hazard_field] = pd.Series([None] * len(out), index=out.index)
        return out

    if points.crs is None:
        raise ValueError("points GeoDataFrame has no CRS")
    if polygons.crs is None:
        raise ValueError("polygons GeoDataFrame has no CRS")

    if not points.crs.equals(polygons.crs):
        polygons = polygons.to_crs(points.crs)

    if hazard_field not in polygons.columns:
        polygons = polygons.copy()
        polygons[hazard_field] = 1

    pg = polygons[[hazard_field, "geometry"]].copy()
    pts = points.reset_index().rename(columns={"index": "pt_idx"})

    j = gpd.sjoin(pts, pg, how="left", predicate="intersects")

    if reducer not in {"max", "min", "first", "sum", "mean", "median"}:
        reducer = "max"

    reduced = (
        j.groupby("pt_idx", as_index=True)
         .agg({"index_right": lambda s: s.notna().any(), hazard_field: reducer})
         .rename(columns={"index_right": "in_hazard"})
    )

    out = points.copy()
    out["in_hazard"] = reduced["in_hazard"].reindex(out.index).fillna(False).astype(bool)
    out[hazard_field] = reduced[hazard_field].reindex(out.index)
    return out
