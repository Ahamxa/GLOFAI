import os, pathlib, yaml, folium, geopandas as gpd

ROOT = pathlib.Path(__file__).resolve().parents[1]
CFG = yaml.safe_load(open(ROOT / "config.yaml", "r"))

REGION = os.getenv("REGION_NAME") or CFG.get("region_name") or (CFG.get("regions") or [None])[0]
if not REGION:
    raise SystemExit("No region specified. Set REGION_NAME env or config.")
SLUG = os.getenv("REGION_SLUG") or REGION.lower().replace(",", "").replace(" ", "-")

OUT = ROOT / "data" / "processed" / SLUG
GPKG = OUT / "gilgit.gpkg"
MAPS = ROOT / "maps" / SLUG
MAPS.mkdir(parents=True, exist_ok=True)

def to_wgs(g):
    if g.crs is None: g = g.set_crs("EPSG:4326", allow_override=True)
    return g.to_crs("EPSG:4326")

def marker_point(geom):
    return geom if geom.geom_type == "Point" else geom.representative_point()

def main():
    boundary = to_wgs(gpd.read_file(GPKG, layer="boundary"))
    water    = to_wgs(gpd.read_file(GPKG, layer="waterways"))
    roads    = to_wgs(gpd.read_file(GPKG, layer="roads"))
    try:
        places = to_wgs(gpd.read_file(GPKG, layer="places_risk"))
    except Exception:
        places = to_wgs(gpd.read_file(GPKG, layer="places"))
        for c, d in [("slope_deg", 0.0), ("in_river_buf", False), ("risk_flag", False)]:
            if c not in places.columns: places[c] = d

    center = [boundary.geometry.iloc[0].centroid.y, boundary.geometry.iloc[0].centroid.x]
    m = folium.Map(location=center, zoom_start=8, tiles="OpenStreetMap")

    folium.GeoJson(boundary, name="Boundary").add_to(m)
    folium.GeoJson(water, name="Rivers", style_function=lambda f: {"weight": 1}).add_to(m)
    folium.GeoJson(roads, name="Roads", style_function=lambda f: {"weight": 0.8, "opacity": 0.7}).add_to(m)

    # Optional: add buffer polygons if present
    try:
        rb = to_wgs(gpd.read_file(GPKG, layer="risk_buffers"))
        folium.GeoJson(rb, name="Risk Buffers", style_function=lambda f: {"weight": 0.5, "opacity": 0.2}).add_to(m)
    except Exception:
        pass

    for _, r in places.iterrows():
        if r.geometry is None: continue
        pt = marker_point(r.geometry); lat, lon = pt.y, pt.x
        name = r.get("name", "(unnamed)") or "(unnamed)"
        slope = r.get("slope_deg", 0.0)
        in_buf = r.get("in_river_buf", False)
        risk = bool(r.get("risk_flag", False))
        folium.CircleMarker(
            location=[lat, lon], radius=4,
            color="red" if risk else "green",
            fill=True, fill_opacity=0.85,
            popup=folium.Popup(f"<b>{name}</b><br>Slope ≈ {slope:.1f}°<br>River buffer: {in_buf}"),
        ).add_to(m)

    folium.LayerControl().add_to(m)
    out_html = MAPS / "index.html"
    m.save(out_html)
    print(f"✔ Map written: {out_html}")

if __name__ == "__main__":
    main()
