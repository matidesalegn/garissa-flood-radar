"""How good are the maps? Choosing the rule in the north, testing it in the south, and the UNOSAT check."""
from __future__ import annotations

import itertools
import logging
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pyogrio
from rasterio.features import rasterize
from scipy.ndimage import binary_dilation

from garissa_flood import detect
from garissa_flood.config import Config
from garissa_flood.grid import Grid
from garissa_flood.maps import CLOUD, FLOOD, OUTSIDE, PERMANENT, Scene
from garissa_flood.remote import DownloadError, download_zip, read_aligned

log = logging.getLogger(__name__)


def f1_score(pred: np.ndarray, ref: np.ndarray, where: np.ndarray, grid: Grid) -> float:
    a = grid.pixel_area_m2()
    row_area = lambda m: float((m & where).sum(1) @ a[:, 0])  # noqa: E731
    tp, both = row_area(pred & ref), row_area(pred) + row_area(ref)
    return 2 * tp / both if both else float("nan")


def scores(pred: np.ndarray, ref: np.ndarray, where: np.ndarray, grid: Grid) -> dict[str, float]:
    """Precision, recall, F1 and overlap by area, inside `where` only. NaN when undefined."""
    a = grid.pixel_area_m2()
    p, r = pred & where, ref & where
    tp, pa, ra = (float((m * a).sum()) / 1e6 for m in (p & r, p, r))
    union = pa + ra - tp
    # One pixel (22 m) of tolerance shows how much of the error is only edges.
    near_r, near_p = binary_dilation(r, detect.EIGHT), binary_dilation(p, detect.EIGHT)
    div = lambda x, y: x / y if y > 0 else float("nan")  # noqa: E731
    return {"radar_km2": pa, "reference_km2": ra, "checked_km2": float((where * a).sum()) / 1e6,
            "precision": div(tp, pa), "recall": div(tp, ra), "f1": div(2 * tp, pa + ra), "iou": div(tp, union),
            "precision_1px": div(float(((p & near_r) * a).sum()) / 1e6, pa),
            "recall_1px": div(float(((r & near_p) * a).sum()) / 1e6, ra)}


def zones(cfg: Config) -> dict[str, np.ndarray]:
    north = np.broadcast_to((cfg.grid.lats > cfg.raw["calibration"]["split_latitude"])[:, None], cfg.grid.shape)
    return {"north (rule chosen here)": north, "south (held out)": ~north}


def calibrate(cfg: Config, scene: Scene | None = None) -> pd.DataFrame:
    """Score every rule in the grid on the northern zone only, with a limit on pre-flood false alarms."""
    s, c = scene or Scene(cfg), cfg.raw["calibration"]
    north = next(iter(zones(cfg).values()))
    optical = {o: s.optical_flood(o) for _, o in c["pairs"]}
    names = list(c["grid"])
    bands = {d: s.bands(d) for d in [*(r for r, _ in c["pairs"]), c["preflood_date"]]}
    base, plain, permanent = s.base, s.plain, s.permanent          # computed once, before the threads start

    def one(combo: tuple) -> dict:
        rule = detect.Rule(**{**s.rule().__dict__, **dict(zip(names, combo, strict=True))})
        flood = {d: detect.classify(*b, *base, plain, permanent, rule) for d, b in bands.items()}
        f1 = [f1_score(flood[r], optical[o][0], optical[o][1] & north, cfg.grid) for r, o in c["pairs"]]
        false = cfg.grid.area_km2(flood[c["preflood_date"]] & north)
        return {**dict(zip(names, combo, strict=True)), "f1_north": float(np.mean(f1)), "false_flood_km2": false,
                "allowed": false <= c["max_false_flood_km2"]}
    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(one, itertools.product(*(c["grid"][n] for n in names))))
    return pd.DataFrame(rows).sort_values(["allowed", "f1_north"], ascending=False, ignore_index=True)


def best_rule(table: pd.DataFrame) -> dict:
    ok = table[table.allowed]
    if ok.empty:
        raise ValueError("no rule meets the false alarm limit")
    return ok.iloc[0].drop(["f1_north", "false_flood_km2", "allowed"]).to_dict()


def against_optical(cfg: Config, scene: Scene | None = None) -> pd.DataFrame:
    s = scene or Scene(cfg)
    rows = []
    for radar, opt in cfg.raw["validation"]["pairs"]:
        pred, (ref, clear) = s.radar_flood(radar), s.optical_flood(opt)
        gap = (pd.Timestamp(opt) - pd.Timestamp(radar)).days
        for zone, z in zones(cfg).items():
            where = clear & z
            share = float((where).sum() / max((s.plain & ~s.permanent & z).sum(), 1))
            rows.append({"radar": radar, "optical": opt, "days_apart": gap, "zone": zone, "clear_share": share,
                         **scores(pred, ref, where, cfg.grid)})
    return pd.DataFrame(rows)


def rule_kinds(cfg: Config, scene: Scene | None = None) -> pd.DataFrame:
    """What each part of the rule adds, with everything else kept at the configured values."""
    s = scene or Scene(cfg)
    north, south = zones(cfg).values()
    never, always = 99.0, -99.0
    kinds = {"dark on the day, no comparison": {"min_drop_db": always, "grow_drop_db": never},
             "dark, and darker than the dry season": {"grow_drop_db": never},
             "the same, grown into weaker darkening": {}}
    ref, clear = s.optical_flood("2024-05-14")
    rows = []
    for name, change in kinds.items():
        rule = detect.Rule(**{**s.rule().__dict__, **change})
        peak = s.radar_flood("2024-05-08", rule)
        rows.append({"rule": name,
                     "false_flood_2_april_km2": cfg.grid.area_km2(s.radar_flood("2024-04-02", rule)),
                     "f1_north": f1_score(peak, ref, clear & north, cfg.grid),
                     **{f"{k}_south": v for k, v in scores(peak, ref, clear & south, cfg.grid).items()
                        if k in ("precision", "recall", "f1")}})
    return pd.DataFrame(rows)


def reference_sensitivity(cfg: Config, scene: Scene | None = None) -> pd.DataFrame:
    """The optical map is also a choice. How do the held-out scores move with its water threshold?"""
    s = scene or Scene(cfg)
    south = list(zones(cfg).values())[1]
    pred = s.radar_flood("2024-05-08")
    _, clear = s.optical_flood("2024-05-14")
    mndwi = s.s2.sel(time="2024-05-14").mndwi.values
    rows = []
    for t in (-0.1, 0.0, 0.1, 0.2):
        with np.errstate(invalid="ignore"):
            r = scores(pred, mndwi > t, clear & south, cfg.grid)
        rows.append({"mndwi_threshold": t, **{k: r[k] for k in ("reference_km2", "precision", "recall", "f1")}})
    return pd.DataFrame(rows)


# --- UNOSAT ---------------------------------------------------------------------------------------

def fetch_unosat(cfg: Config) -> list[Path]:
    """Download the two UNOSAT shapefile packages (57 MB each) once, and check that each is whole."""
    return [download_zip(u["url"], cfg.path("reference", f"unosat_{date}.zip"))
            for date, u in cfg.raw["validation"]["unosat"].items()]


def read_unosat(path: Path, layers: dict[str, str]) -> dict[str, gpd.GeoDataFrame]:
    """The named layers of a UNOSAT zip. Stops if a name is not there exactly once, and never picks another."""
    if not zipfile.is_zipfile(path):
        raise DownloadError(f"{path} is not a whole zip. Run `garissa-flood fetch-unosat` again, it repairs the file")
    with zipfile.ZipFile(path) as z:
        shp = [n for n in z.namelist() if n.lower().endswith(".shp")]
    out = {}
    for what, name in layers.items():
        hits = [n for n in shp if Path(n).stem == name]
        if len(hits) != 1:
            raise ValueError(f"{path.name} holds {len(hits)} layers named {name}; it has {sorted(shp)}")
        log.info("%s, %s: %s", path.name, what, name)
        g = pyogrio.read_dataframe(f"/vsizip/{path}/{hits[0]}")
        out[what] = g[g.geometry.notna()].to_crs("EPSG:4326")
    return out


def burn(g: gpd.GeoDataFrame, grid: Grid) -> np.ndarray:
    return rasterize(((x, 1) for x in g.geometry), out_shape=grid.shape, transform=grid.transform,
                     fill=0, dtype="uint8").astype(bool)


def against_unosat(cfg: Config, folder: Path) -> pd.DataFrame:
    """Radar and Sentinel-2 maps against UNOSAT, inside the area UNOSAT analysed.

    The score that counts is against the UN's flood layer. The same score against all the water it mapped is
    printed beside it, so the choice of layer is in the open. `under_un_cloud_km2` is the part of the map's flood
    that lies where the UN's own image was cloudy; it is reported and changes no score.
    Reads the finished maps from `folder`, so the scenes are not needed.
    """
    rows = []
    for radar, ref_date in cfg.raw["validation"]["unosat_pairs"]:
        path = cfg.path("reference", f"unosat_{ref_date}.zip")
        if not path.exists():
            raise FileNotFoundError(f"{path} is missing; run `garissa-flood fetch-unosat` first")
        names = {k: v for k, v in cfg.raw["validation"]["unosat"][ref_date].items() if k != "url"}
        un = {k: burn(g, cfg.grid) for k, g in read_unosat(path, names).items()}
        for kind, date in (("radar", radar), ("optical", ref_date)):
            tif = folder / f"{kind}_{date}.tif"
            if not tif.exists():
                continue
            m = read_aligned(str(tif), cfg.grid)
            # The river is left out for both. Cloud and land outside the floodplain is unknown to the optical map.
            where = un["area"] & (m != PERMANENT) & (True if kind == "radar" else ~np.isin(m, [CLOUD, OUTSIDE]))
            hidden = cfg.grid.area_km2((m == FLOOD) & where & un["cloud"]) if "cloud" in un else float("nan")
            rows += [{"map": kind, "date": date, "unosat": ref_date, "un_layer": layer,
                      **scores(m == FLOOD, un[layer], where, cfg.grid), "under_un_cloud_km2": hidden}
                     for layer in ("flood", "water")]
    return pd.DataFrame(rows)
