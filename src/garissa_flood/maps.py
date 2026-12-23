"""Turn the cubes into flood maps: smoothed features with Dask, then the rule for each date."""
from __future__ import annotations

import logging
from functools import cached_property

import dask.array as da
import numpy as np
import xarray as xr
from scipy.ndimage import binary_dilation

from garissa_flood import detect
from garissa_flood.config import Config
from garissa_flood.ingest import ATTRS, CHUNK

log = logging.getLogger(__name__)
DRY, FLOOD, PERMANENT, CLOUD, OUTSIDE = 0, 1, 2, 3, 255


def features(cfg: Config) -> None:
    """Smoothed backscatter in dB for every date, plus the dry season average of each pixel."""
    size, half = cfg.raw["detection"]["smooth_px"], cfg.raw["detection"]["smooth_px"] // 2
    base = cfg.raw["radar"]["baseline_dates"]
    with xr.open_zarr(cfg.path("cubes", "s1.zarr"), chunks={"time": 1, "y": CHUNK, "x": CHUNK}) as s1:
        out = {}
        for b in ("vv", "vh"):
            db = da.map_overlap(lambda a: np.stack([detect.smooth_db(p, size) for p in a]), s1[b].data,
                                depth={0: 0, 1: half, 2: half}, boundary="none", dtype="float32",
                                meta=np.empty((0, 0, 0), "float32"))
            x = xr.DataArray(db, dims=("time", "y", "x"), coords=s1[b].coords)
            out[b] = x
            out[f"base_{b}"] = x.sel(time=base).mean("time", skipna=True).astype("float32")
        xr.Dataset(out, attrs=ATTRS).to_zarr(cfg.path("cubes", "features.zarr"), mode="w")


class Scene:
    """Everything the later steps need, read once."""

    def __init__(self, cfg: Config):
        self.cfg, self.grid = cfg, cfg.grid
        self.feat = xr.open_zarr(cfg.path("cubes", "features.zarr"))
        self.static = xr.open_zarr(cfg.path("cubes", "static.zarr"))
        self.s2 = xr.open_zarr(cfg.path("cubes", "s2.zarr"))

    @cached_property
    def river(self) -> np.ndarray:
        return detect.permanent_water(self.static.water_occurrence.values,
                                      self.cfg.raw["floodplain"]["permanent_occurrence_pct"])

    @cached_property
    def permanent(self) -> np.ndarray:
        """Permanent water with its edge, left out of every flood map and score."""
        return binary_dilation(self.river, detect.EIGHT, iterations=self.cfg.raw["floodplain"]["permanent_buffer_px"])

    @cached_property
    def plain(self) -> np.ndarray:
        f = self.cfg.raw["floodplain"]
        ns, ew = self.grid.pixel_size_m()
        return detect.floodplain(self.river, self.static.dem.values, (float(ns.mean()), float(ew.mean())),
                                 f["min_river_px"], f["max_height_above_river_m"], f["max_distance_from_river_m"])

    @cached_property
    def base(self) -> tuple[np.ndarray, np.ndarray]:
        return self.feat.base_vv.values, self.feat.base_vh.values

    def bands(self, date: str) -> tuple[np.ndarray, np.ndarray]:
        x = self.feat.sel(time=date)
        return x.vv.values, x.vh.values

    def rule(self) -> detect.Rule:
        d = self.cfg.raw["detection"]
        return detect.Rule(**{k: d[k] for k in detect.Rule.__dataclass_fields__})

    def radar_flood(self, date: str, rule: detect.Rule | None = None) -> np.ndarray:
        return detect.classify(*self.bands(date), *self.base, self.plain, self.permanent, rule or self.rule())

    def optical_flood(self, date: str) -> tuple[np.ndarray, np.ndarray]:
        """(flood, clear): open or shallow water seen by Sentinel-2, and where the sky was clear."""
        o, x = self.cfg.raw["optical"], self.s2.sel(time=date)
        clear = detect.clear_sky(x.scl.values, o["clear_classes"], o["cloud_buffer_px"]) & self.plain & ~self.permanent
        with np.errstate(invalid="ignore"):
            return (x.mndwi.values > o["mndwi_threshold"]) & clear, clear


def flood_maps(cfg: Config) -> dict[str, float]:
    """One class map per event date, written as Zarr. Returns flooded km2 per date."""
    s = Scene(cfg)
    dates = cfg.raw["radar"]["event_dates"]
    out, km2 = np.full((len(dates), *cfg.grid.shape), OUTSIDE, "uint8"), {}
    for i, d in enumerate(dates):
        flood = s.radar_flood(d)
        out[i][s.plain] = DRY
        out[i][flood] = FLOOD
        out[i][s.permanent & s.plain] = PERMANENT
        km2[d] = round(cfg.grid.area_km2(flood), 2)
        log.info("%s: %.1f km2 flooded", d, km2[d])
    xr.Dataset({"flood": (("time", "y", "x"), out)},
               coords={"time": np.array(dates, "datetime64[ns]"), "y": cfg.grid.lats, "x": cfg.grid.lons},
               attrs={**ATTRS, "classes": "0 dry, 1 flood, 2 permanent water, 255 outside the floodplain"},
               ).chunk({"time": 1, "y": CHUNK, "x": CHUNK}).to_zarr(cfg.path("out", "flood.zarr"), mode="w")
    return km2
