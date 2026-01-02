import os, sys, yaml, time, pathlib, subprocess, folium, geopandas as gpd

ROOT = pathlib.Path(__file__).resolve().parent
SCRIPTS = ROOT / "scripts"
CFG = yaml.safe_load(open(ROOT / "config.yaml", "r"))
REGIONS = CFG.get("regions") or [CFG.get("region_name")]

STEPS = ["fetch_osm.py", "fetch_dem.py", "hazards.py", "make_map.py"]

def slugify(name: str) -> str:
    return name.lower().replace(",", "").replace(" ", "-")

def run_region(region: str):
    slug = slugify(region)
    env = os.environ.copy()
    env["REGION_NAME"] = region
    env["REGION_SLUG"] = slug
    for step in STEPS:
        print(f"\n=== [{slug}] RUNNING {step} ===")
        subprocess.run([sys.executable, str(SCRIPTS / step)], check=True, env=env)
    return slug

def build_combined_map(slugs):
    # Center on first region
    gpkg0 = ROOT / "data" / "processed" / slugs[0] / "gilgit.gpkg"
    b0 = gpd.read_file(gpkg0, layer="boundary").to_crs("EPSG:4326")
    center = [b0.geometry.iloc[0].centroid.y, b0.geometry.iloc[0].centroid.x]
    m = folium.Map(location=center, zoom_start=7, tiles="OpenStreetMap")

    for slug in slugs:
        gpkg = ROOT / "data" / "processed" / slug / "gilgit.gpkg"
        boundary = gpd.read_file(gpkg, layer="boundary").to_crs("EPSG:4326")
        rivers   = gpd.read_file(gpkg, layer="waterways").to_crs("EPSG:4326")
        roads    = gpd.read_file(gpkg, layer="roads").to_crs("EPSG:4326")
        try:
            places = gpd.read_file(gpkg, layer="places_risk").to_crs("EPSG:4326")
        except Exception:
            places = gpd.read_file(gpkg, layer="places").to_crs("EPSG:4326")

        grp = folium.FeatureGroup(name=f"{slug}", show=False)
        folium.GeoJson(boundary, name=f"{slug}-boundary").add_to(grp)
        folium.GeoJson(rivers, name=f"{slug}-rivers", style_function=lambda f: {"weight": 1}).add_to(grp)
        folium.GeoJson(roads, name=f"{slug}-roads", style_function=lambda f: {"weight": 0.8, "opacity": 0.7}).add_to(grp)

        for _, r in places.iterrows():
            if r.geometry is None: continue
            pt = r.geometry if r.geometry.geom_type == "Point" else r.geometry.representative_point()
            lat, lon = pt.y, pt.x
            risk = bool(r.get("risk_flag", False))
            slope = r.get("slope_deg", 0.0)
            name = r.get("name", "(unnamed)") or "(unnamed)"
            folium.CircleMarker(
                location=[lat, lon], radius=3,
                color="red" if risk else "green",
                fill=True, fill_opacity=0.85,
                popup=folium.Popup(f"<b>{name}</b><br>Slope ≈ {slope:.1f}°<br>Risk: {risk}"),
            ).add_to(grp)

        grp.add_to(m)

    folium.LayerControl().add_to(m)
    outdir = ROOT / "maps" / "gilgit-baltistan"
    outdir.mkdir(parents=True, exist_ok=True)
    out = outdir / "index.html"
    m.save(out)
    print(f"\n✔ Combined GB map written: {out}")

def main():
    slugs = []
    for region in REGIONS:
        slug = run_region(region); slugs.append(slug)
        time.sleep(2)  # be gentle to Overpass/API
    build_combined_map(slugs)

if __name__ == "__main__":
    main()
