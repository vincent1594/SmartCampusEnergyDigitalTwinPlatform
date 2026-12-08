"""北電錶設備主檔:networks/north/assets/*.csv (共用載入器見 networks/asset_register.py)。"""
from pathlib import Path

from networks.asset_register import AssetError, AssetRegister, validate  # noqa: F401  (AssetError/validate 供測試)

REGISTER = AssetRegister(Path(__file__).resolve().parent.parent / "assets")
tables = REGISTER.tables
feeders = REGISTER.feeders
building_loads = REGISTER.building_loads
load_building = REGISTER.load_building
building_area = REGISTER.building_area
microgrid_sites = REGISTER.microgrid_sites
