import pathlib
from glofai.config import load_settings

ROOT = pathlib.Path(__file__).resolve().parents[1]

class Paths:
    def __init__(self, region_slug: str):
        self.root = ROOT
        self.data = ROOT / "data"
        self.maps = ROOT / "maps"
        self.raw = self.data / "raw" / region_slug
        self.proc = self.data / "processed" / region_slug
        self.gpkg = self.proc / "gilgit.gpkg"
        self.dem_tif = self.proc / "dem.tif"
        self.slope_tif = self.proc / "slope_deg.tif"
        self.map_html = self.maps / region_slug / "index.html"

    def ensure(self):
        for p in [self.raw, self.proc, self.map_html.parent]:
            p.mkdir(parents=True, exist_ok=True)
        return self

def paths_for(region_slug: str) -> Paths:
    return Paths(region_slug).ensure()
