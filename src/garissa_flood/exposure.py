"""Who and what was in the water: cropland, people and health facilities, per map and per H3 cell."""
from __future__ import annotations

import logging

import geopandas as gpd
import h3
import numpy as np
import pandas as pd
from scipy.ndimage import distance_transform_edt

from garissa_flood import facilities
from garissa_flood.config import Config
from garissa_flood.grid import Grid
from garissa_flood.maps import Scene

log = logging.getLogger(__name__)


def extents(cfg: Config, s: Scene) -> dict[str, np.ndarray]:
    """Land each sensor saw flooded on any date of the flood window, and by either one. A union, not the peak day."""
    e = cfg.raw["exposure"]
    first, last = e["flood_window"]
    radar = np.zeros(cfg.grid.shape, bool)
    for d in (d for d in cfg.raw["radar"]["event_dates"] if first <= d <= last):
        radar |= s.radar_flood(d)
    optical = np.zeros(cfg.grid.shape, bool)
    for d in e["optical_dates"]:
        optical |= s.optical_flood(d)[0]
    return {"radar": radar, "optical": optical, "either": radar | optical}


def totals(flood: np.ndarray, cropland: np.ndarray, people: np.ndarray, grid: Grid) -> dict[str, float]:
    ha = grid.pixel_area_m2() / 1e4
    return {"flood_km2": float((flood * ha).sum()) / 100, "cropland_ha": float((flood * cropland * ha).sum()),
            "people": float(people[flood].sum())}


def h3_table(masks: dict[str, np.ndarray], where: np.ndarray, cropland: np.ndarray, people: np.ndarray,
             grid: Grid, resolution: int) -> pd.DataFrame:
    """Sum pixels into H3 cells by pixel centre. Every pixel of `where` lands in exactly one cell."""
    r, c = np.nonzero(where)
    lats, lons, ha = grid.lats, grid.lons, grid.pixel_area_m2()[:, 0] / 1e4
    cells = [h3.latlng_to_cell(a, o, resolution) for a, o in zip(lats[r], lons[c], strict=True)]
    df = pd.DataFrame({"h3": cells, "land_ha": ha[r], "cropland_ha": cropland[r, c] * ha[r], "people": people[r, c]})
    for name, m in masks.items():
        f = m[r, c]
        df[f"{name}_flood_ha"] = f * df.land_ha
        df[f"{name}_cropland_ha"] = f * df.cropland_ha
        df[f"{name}_people"] = f * df.people
    return df.groupby("h3", as_index=False).sum().sort_values("h3", ignore_index=True)


def facility_table(g: gpd.GeoDataFrame, masks: dict[str, np.ndarray], grid: Grid, near_m: float) -> pd.DataFrame:
    """Distance from each facility to the nearest flood pixel, for each map."""
    p = g.geometry.to_crs(facilities.METRIC).centroid.to_crs("EPSG:4326")
    row = np.floor((grid.north - p.y.to_numpy()) / grid.res).astype(int)
    col = np.floor((p.x.to_numpy() - grid.west) / grid.res).astype(int)
    ns, ew = grid.pixel_size_m()
    out = pd.DataFrame({"id": g.id, "name": g.name, "level": g.level, "source": g.source, "lon": p.x, "lat": p.y})
    for name, m in masks.items():
        d = (distance_transform_edt(~m, sampling=(float(ns.mean()), float(ew.mean()))) if m.any()
             else np.full(m.shape, np.inf))
        out[f"{name}_distance_m"] = d[row, col].round(0)
        out[f"{name}_status"] = np.where(d[row, col] == 0, "in water",
                                         np.where(d[row, col] <= near_m, "near water", "clear"))
    return out


def run(cfg: Config) -> dict:
    s, e = Scene(cfg), cfg.raw["exposure"]
    crop, people = s.static.cropland.values, s.static.population.values
    masks = extents(cfg, s)
    cells = h3_table(masks, s.plain, crop, people, cfg.grid, e["h3_resolution"])
    fac = facility_table(facilities.load(cfg), masks, cfg.grid, e["facility_near_m"])
    poly = gpd.GeoSeries.from_wkt([_wkt(c) for c in cells.h3], crs="EPSG:4326")
    gpd.GeoDataFrame(cells, geometry=poly).to_parquet(cfg.path("out", "h3_exposure.parquet"), compression="zstd")
    gpd.GeoDataFrame(fac, geometry=gpd.points_from_xy(fac.lon, fac.lat), crs="EPSG:4326").to_parquet(
        cfg.path("out", "facilities.parquet"), compression="zstd")
    by_date = [{"map": "radar", "date": d, **totals(s.radar_flood(d), crop, people, cfg.grid)}
               for d in cfg.raw["radar"]["event_dates"]]
    for d in cfg.raw["optical"]["scenes"]:
        flood, clear = s.optical_flood(d)
        by_date.append({"map": "optical", "date": d, **totals(flood, crop, people, cfg.grid),
                        "clear_share": float(clear.sum() / (s.plain & ~s.permanent).sum())})
    pd.DataFrame(by_date).to_parquet(cfg.path("out", "flood_by_date.parquet"))
    return {"largest_extent": {k: totals(m, crop, people, cfg.grid) for k, m in masks.items()},
            "study_area": {"floodplain_km2": cfg.grid.area_km2(s.plain),
                           "cropland_ha": totals(s.plain, crop, people, cfg.grid)["cropland_ha"],
                           "people_floodplain": float(people[s.plain].sum()), "people_all": float(people.sum()),
                           "facilities": len(fac)}}


def _wkt(cell: str) -> str:
    ring = [(o, a) for a, o in h3.cell_to_boundary(cell)]
    return "POLYGON((" + ", ".join(f"{x} {y}" for x, y in [*ring, ring[0]]) + "))"
