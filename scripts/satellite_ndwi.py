#!/usr/bin/env python3
"""
Compute Sentinel-2 NDWI water layer for a region and save to your processed folder.
Assumes your pipeline already created 'data/processed/<region>/gilgit.gpkg' with a 'boundary' layer.
"""
import argparse
from pathlib import Path
from glofai.satellite.ndwi import run_satellite_ndwi

def main():
    p = argparse.ArgumentParser(description="Fetch Sentinel-2, compute NDWI water layer.")
    p.add_argument("--region", required=True, help="Region name, e.g., 'Gilgit District, Gilgit-Baltistan, Pakistan'")
    p.add_argument("--root", default=".", help="Project root (defaults to current dir)")
    p.add_argument("--start", default="2024-06-01", help="Time start (YYYY-MM-DD)")
    p.add_argument("--end", default="2025-09-01", help="Time end (YYYY-MM-DD)")
    p.add_argument("--cloud", type=int, default=20, help="Max cloud cover percent")
    p.add_argument("--thresh", type=float, default=0.2, help="NDWI water threshold")
    args = p.parse_args()

    out = run_satellite_ndwi(
        project_root=Path(args.root).resolve(),
        region_name=args.region,
        time_start=args.start,
        time_end=args.end,
        max_cloud=args.cloud,
        water_thresh=args.thresh,
    )
    print(out)

if __name__ == "__main__":
    main()
