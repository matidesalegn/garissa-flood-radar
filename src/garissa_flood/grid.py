"""The analysis grid: a window of the radar product's own pixel grid, so radar is never resampled."""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from rasterio.transform import Affine, from_origin

_A = 6378137.0                # WGS84 semi-major axis (m)
_E2 = 6.69437999014e-3        # WGS84 first eccentricity squared


@dataclass(frozen=True)
class Grid:
    west: float
    north: float
    res: float
    width: int
    height: int

    @classmethod
    def from_bbox(cls, bbox: list[float], res: float) -> Grid:
        """Snap a bounding box outward to whole pixels of a grid anchored at 0, 0 degrees."""
        w, s, e, n = bbox
        c0, c1 = math.floor(w / res + 1e-6), math.ceil(e / res - 1e-6)
        r0, r1 = math.floor(s / res + 1e-6), math.ceil(n / res - 1e-6)
        return cls(round(c0 * res, 10), round(r1 * res, 10), res, c1 - c0, r1 - r0)

    @property
    def shape(self) -> tuple[int, int]:
        return self.height, self.width

    @property
    def transform(self) -> Affine:
        return from_origin(self.west, self.north, self.res, self.res)

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        return (self.west, self.north - self.height * self.res, self.west + self.width * self.res, self.north)

    @property
    def lons(self) -> np.ndarray:
        return self.west + (np.arange(self.width) + 0.5) * self.res

    @property
    def lats(self) -> np.ndarray:
        return self.north - (np.arange(self.height) + 0.5) * self.res

    def pixel_size_m(self) -> tuple[np.ndarray, np.ndarray]:
        """(north-south, east-west) pixel size in metres for each row, on the WGS84 ellipsoid."""
        phi = np.radians(self.lats)
        w = np.sqrt(1 - _E2 * np.sin(phi) ** 2)
        d = np.radians(self.res)
        return _A * (1 - _E2) / w**3 * d, _A / w * np.cos(phi) * d

    def pixel_area_m2(self) -> np.ndarray:
        """Area of a pixel in each row, shaped (height, 1) so it broadcasts over a mask."""
        ns, ew = self.pixel_size_m()
        return (ns * ew)[:, None]

    def area_km2(self, mask: np.ndarray) -> float:
        return float((mask * self.pixel_area_m2()).sum() / 1e6)
