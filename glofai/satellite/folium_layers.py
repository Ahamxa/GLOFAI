"""Helper to add satellite layers to your existing Folium map."""
import json
import folium
from pathlib import Path

def add_satellite_basemaps(m):
    folium.TileLayer("CartoDB positron", name="Light").add_to(m)
    folium.TileLayer("CartoDB dark_matter", name="Dark").add_to(m)
    # ESRI World Imagery (visual satellite basemap)
    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        attr="Esri World Imagery",
        name="Esri Satellite",
        overlay=False,
        control=True,
    ).add_to(m)

def add_water_geojson(m, water_geojson_path: Path, color="#2c7fb8"):
    p = Path(water_geojson_path)
    if not p.exists():
        return
    gj = folium.GeoJson(
        data=json.loads(p.read_text(encoding="utf-8")),
        name="Detected Water (NDWI)",
        style_function=lambda _: {"color": color, "weight": 1, "fillOpacity": 0.4},
        tooltip=folium.features.GeoJsonTooltip(fields=[]),
    )
    gj.add_to(m)