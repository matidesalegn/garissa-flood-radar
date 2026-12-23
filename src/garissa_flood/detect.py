"""The flood rule, as pure functions on arrays.

A pixel is flood when it turned into water: dark in both polarisations now, and clearly darker
than its own dry season average. Weaker darkening counts only where it touches such water.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.ndimage import binary_dilation, distance_transform_edt, label, uniform_filter

EIGHT = np.ones((3, 3), bool)


@dataclass(frozen=True)
class Rule:
    water_vv_db: float
    water_vh_db: float
    min_drop_db: float
    min_patch_px: int
    grow_drop_db: float


def smooth_db(power: np.ndarray, size: int) -> np.ndarray:
    """Average linear power over a small square, ignoring gaps, then convert to decibels."""
    valid = np.isfinite(power)
    total = uniform_filter(np.where(valid, power, 0).astype("float64"), size, mode="nearest")
    share = uniform_filter(valid.astype("float64"), size, mode="nearest")
    with np.errstate(divide="ignore", invalid="ignore"):
        out = 10 * np.log10(total / share)
    return np.where(valid & (total > 0), out, np.nan).astype("float32")


def smooth_mean(a: np.ndarray, size: int) -> np.ndarray:
    """Moving average that ignores NaN."""
    valid = np.isfinite(a)
    total = uniform_filter(np.where(valid, a, 0).astype("float64"), size, mode="nearest")
    share = uniform_filter(valid.astype("float64"), size, mode="nearest")
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(valid, total / share, np.nan)


def big_patches(mask: np.ndarray, min_px: int) -> np.ndarray:
    """Connected patches (diagonals count) of at least `min_px` pixels."""
    lab, _ = label(mask, EIGHT)
    size = np.bincount(lab.ravel())
    size[0] = 0
    return (size >= min_px)[lab]


def grow(seed: np.ndarray, allowed: np.ndarray) -> np.ndarray:
    """Every connected patch of `seed | allowed` that holds at least one seed pixel."""
    lab, n = label(seed | allowed, EIGHT)
    keep = np.zeros(n + 1, bool)
    keep[np.unique(lab[seed])] = True
    keep[0] = False
    return keep[lab]


def permanent_water(occurrence: np.ndarray, min_pct: int) -> np.ndarray:
    return (occurrence >= min_pct) & (occurrence <= 100)       # 255 is no data


def floodplain(permanent: np.ndarray, dem: np.ndarray, pixel_m: tuple[float, float], min_river_px: int,
               max_height_m: float, max_distance_m: float) -> np.ndarray:
    """Pixels close to the river and not much higher than the river pixel nearest to them."""
    river = big_patches(permanent, min_river_px)
    if not river.any():
        raise ValueError("no river pixels in the permanent water layer")
    dist, (r, c) = distance_transform_edt(~river, sampling=pixel_m, return_indices=True)
    return (dem - dem[r, c] < max_height_m) & (dist < max_distance_m)


def classify(vv: np.ndarray, vh: np.ndarray, base_vv: np.ndarray, base_vh: np.ndarray, plain: np.ndarray,
             permanent: np.ndarray, rule: Rule) -> np.ndarray:
    """Flood mask for one date. All inputs in dB; `permanent` is already buffered."""
    drop = (base_vv - vv + base_vh - vh) / 2
    drop = np.where(plain, drop, np.nan)
    with np.errstate(invalid="ignore"):
        dark = plain & (vv < rule.water_vv_db) & (vh < rule.water_vh_db) & (drop > rule.min_drop_db)
        sure = big_patches(dark | (permanent & plain), rule.min_patch_px) & dark
        weak = plain & (smooth_mean(drop, 3) > rule.grow_drop_db)
    return grow(sure, weak) & ~permanent


def clear_sky(scl: np.ndarray, clear_classes: list[int], buffer_px: int) -> np.ndarray:
    """Clear pixels, away from the edge of cloud and cloud shadow (classes 3, 8, 9, 10)."""
    cloud = np.isin(scl, [3, 8, 9, 10])
    near = binary_dilation(cloud, EIGHT, iterations=buffer_px) if buffer_px else cloud
    return np.isin(scl, clear_classes) & ~near
