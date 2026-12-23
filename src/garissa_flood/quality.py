"""Checks on the finished run. An error stops the pipeline; a warning is written into the report."""
from __future__ import annotations

import numpy as np
import pandas as pd
import xarray as xr

from garissa_flood import exposure
from garissa_flood.config import Config
from garissa_flood.ingest import read_manifest
from garissa_flood.maps import FLOOD, OUTSIDE, PERMANENT, Scene


def check(name: str, ok: bool, detail: str, severity: str = "error") -> dict:
    return {"check": name, "ok": bool(ok), "severity": severity, "detail": detail}


def run(cfg: Config) -> pd.DataFrame:
    s, out = Scene(cfg), []
    for kind, dates in (("s1", cfg.radar_dates), ("s2", sorted(cfg.raw["optical"]["scenes"]))):
        have = read_manifest(cfg.path("cubes", f"{kind}.manifest.json"))
        out.append(check(f"{kind}_all_dates_read", set(have) >= set(dates), f"{len(have)} of {len(dates)} dates"))
    vv = s.feat.vv
    for d in cfg.radar_dates:
        a = vv.sel(time=d).values
        gap = float(np.isnan(a[s.plain]).mean())
        out.append(check(f"radar_gaps_{d}", gap < 0.01, f"{gap:.3%} of the floodplain has no radar value"))
    med = [float(np.nanmedian(vv.sel(time=d).values[~s.plain])) for d in cfg.raw["radar"]["baseline_dates"]]
    out.append(check("dry_season_is_stable", max(med) - min(med) < 1.0,
                     f"median VV outside the floodplain moves {max(med) - min(med):.2f} dB between baseline dates"))
    with xr.open_zarr(cfg.path("out", "flood.zarr")) as z:
        f = z.flood.values
        dates = list(z.time.dt.strftime("%Y-%m-%d").values)
    out.append(check("classes_valid", set(np.unique(f)) <= {0, FLOOD, PERMANENT, OUTSIDE}, f"{np.unique(f).tolist()}"))
    out.append(check("no_flood_outside_the_floodplain", not (f[:, ~s.plain] == FLOOD).any(), "flood pixels outside: 0"))
    area = {d: cfg.grid.area_km2(f[i] == FLOOD) for i, d in enumerate(dates)}
    limit = cfg.raw["calibration"]["max_false_flood_km2"]
    pre = area[cfg.raw["calibration"]["preflood_date"]]
    out.append(check("little_flood_before_the_flood", pre <= 2 * limit, f"{pre:.1f} km2 on the pre-flood date"))
    masks = exposure.extents(cfg, s)
    cells = pd.read_parquet(cfg.path("out", "h3_exposure.parquet"), columns=None).drop(columns="geometry")
    ha, people = cfg.grid.pixel_area_m2() / 1e4, s.static.population.values
    for name, m in masks.items():
        a, b = float((m * ha).sum()), float(cells[f"{name}_flood_ha"].sum())
        out.append(check(f"h3_area_matches_raster_{name}", abs(a - b) <= 1e-6 * max(a, 1),
                         f"{a:.1f} ha and {b:.1f} ha"))
        a, b = float(people[m].sum()), float(cells[f"{name}_people"].sum())
        out.append(check(f"h3_people_match_raster_{name}", abs(a - b) <= 1e-6 * max(a, 1), f"{a:.0f} and {b:.0f}"))
    total = read_manifest(cfg.path("cubes", "static.manifest.json"))["population_total"]
    out.append(check("no_person_lost_on_the_grid", abs(float(people.sum()) - total) < 1, f"{total:.0f} people"))
    fac = pd.read_parquet(cfg.path("out", "facilities.parquet"), columns=["id"])
    out.append(check("enough_mapped_facilities", len(fac) >= 30, f"only {len(fac)} facilities are on open maps here",
                     "warning"))
    return pd.DataFrame(out)


def enforce(table: pd.DataFrame) -> None:
    bad = table[~table.ok & (table.severity == "error")]
    if len(bad):
        raise SystemExit("quality checks failed:\n" + bad.to_string(index=False))
