from __future__ import annotations
import os, pathlib, typing as T
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]

def load_yaml(path: pathlib.Path) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}

def env_or(cfg: dict, path: T.List[str], env_name: str, default=None):
    """Read config at nested path, allow override by env var."""
    cur = cfg
    for p in path:
        if not isinstance(cur, dict) or p not in cur:
            cur = None
            break
        cur = cur[p]
    return os.getenv(env_name, cur if cur is not None else default)

class Settings:
    def __init__(self, cfg: dict):
        self._cfg = cfg

        # Regions
        self.region_name: str = os.getenv("REGION_NAME") or cfg.get("region_name") \
            or (cfg.get("regions") or [None])[0]
        if not self.region_name:
            raise SystemExit("No region specified. Set REGION_NAME env or config.region_name/regions.")

        self.region_slug: str = (os.getenv("REGION_SLUG")
                                 or self.region_name.lower().replace(",", "").replace(" ", "-"))

        # CRS
        self.crs: str = cfg.get("crs", "EPSG:4326")
        self.meter_crs: str | None = cfg.get("meter_crs")  # can be None → auto-UTM later

        # DEM
        self.demtypes = cfg.get("dem", {}).get("demtypes", ["COP30", "SRTMGL1_E", "SRTMGL1"])
        self.opentopo_api_key = env_or(cfg, ["dem", "api_key"], "OPENTOPO_API_KEY")
        self.dem_timeout = int(cfg.get("dem", {}).get("timeout_sec", 180))
        self.dem_retries = int(cfg.get("dem", {}).get("retries", 3))
        self.dem_retry_sleep = int(cfg.get("dem", {}).get("retry_sleep_sec", 5))

        # Buffers & risk
        self.buf_river_m = float(cfg.get("buffers", {}).get("river_m", 500))
        self.buf_road_m  = float(cfg.get("buffers", {}).get("road_m", 300))
        self.slope_deg_high = float(cfg.get("risk_thresholds", {}).get("slope_deg_high", 30.0))

        # Flood params (for later hazards)
        self.flow_accum_threshold = int(cfg.get("flood", {}).get("flow_accum_threshold", 2000))

        # Regions list
        self.regions = cfg.get("regions") or [self.region_name]

def load_settings(config_path: pathlib.Path | None = None) -> Settings:
    cfg = load_yaml(config_path or (ROOT / "config.yaml"))
    return Settings(cfg)
