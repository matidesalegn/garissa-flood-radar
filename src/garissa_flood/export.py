"""Files other tools can open: GeoTIFF maps per date and GeoParquet polygons of the flood.

The per-date maps are small enough to keep in the repository, so anyone can look at them or score
them against another map without downloading the scenes.
"""
from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.features import shapes
from shapely.geometry import shape

from garissa_flood.config import Config
from garissa_flood.exposure import extents
from garissa_flood.maps import CLOUD, DRY, FLOOD, OUTSIDE, PERMANENT, Scene

MAPS = Path("docs/results/maps")
COLOURS = {DRY: (255, 255, 255), FLOOD: (37, 125, 224), PERMANENT: (154, 154, 154), CLOUD: (225, 225, 225),
           OUTSIDE: (240, 240, 240)}


def write_cog(path, layers: dict[str, np.ndarray], transform) -> None:
    """One 0/1 band per layer."""
    first = next(iter(layers.values()))
    with rasterio.open(path, "w", driver="COG", width=first.shape[1], height=first.shape[0], count=len(layers),
                       dtype="uint8", crs="EPSG:4326", transform=transform, compress="deflate",
                       blocksize=512, overview_resampling="mode") as ds:
        for i, (name, a) in enumerate(layers.items(), 1):
            ds.write(a.astype("uint8"), i)
            ds.set_band_description(i, name)


def polygons(layers: dict[str, np.ndarray], transform) -> gpd.GeoDataFrame:
    """Pixel-exact polygons, so their area equals the raster's."""
    rows = [(name, shape(g)) for name, a in layers.items()
            for g, v in shapes(a.astype("uint8"), mask=a, transform=transform) if v == 1]
    return gpd.GeoDataFrame({"map": [r[0] for r in rows]}, geometry=[r[1] for r in rows], crs="EPSG:4326")


def class_map(flood: np.ndarray, plain: np.ndarray, permanent: np.ndarray,
              clear: np.ndarray | None = None) -> np.ndarray:
    out = np.full(flood.shape, OUTSIDE, "uint8")
    out[plain] = DRY if clear is None else CLOUD
    if clear is not None:
        out[clear] = DRY
    out[permanent & plain] = PERMANENT
    out[flood] = FLOOD
    return out


def write_map(path: Path, a: np.ndarray, transform) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(path, "w", driver="GTiff", width=a.shape[1], height=a.shape[0], count=1, dtype="uint8",
                       crs="EPSG:4326", transform=transform, compress="deflate", predictor=1, tiled=True,
                       blockxsize=512, blockysize=512, zlevel=9) as ds:
        ds.write(a, 1)
        ds.write_colormap(1, COLOURS)
        ds.update_tags(classes="0 dry, 1 flood, 2 river, 3 cloud, 255 outside the floodplain",
                       credit="Contains modified Copernicus Sentinel data 2024")


def run(cfg: Config, folder: Path = MAPS) -> dict:
    s = Scene(cfg)
    for d in cfg.raw["radar"]["event_dates"]:
        write_map(folder / f"radar_{d}.tif", class_map(s.radar_flood(d), s.plain, s.permanent), cfg.grid.transform)
    for d in cfg.raw["optical"]["scenes"]:
        flood, clear = s.optical_flood(d)
        write_map(folder / f"optical_{d}.tif", class_map(flood, s.plain, s.permanent, clear), cfg.grid.transform)
    m = extents(cfg, s)
    layers = {"radar": m["radar"], "optical": m["optical"]}
    write_cog(cfg.path("out", "largest_extent.tif"), layers, cfg.grid.transform)
    g = polygons(layers, cfg.grid.transform)
    g.to_parquet(cfg.path("out", "largest_extent.parquet"), compression="zstd")
    return {"polygons": len(g)}
