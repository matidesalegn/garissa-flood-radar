"""Read the analysis window of every scene into Zarr cubes, and the static layers into one Zarr group.

Each date is written once. A manifest keeps the source ETags and a SHA-256 of the pixels that
were read, so a rerun skips dates that are already complete and a changed source is read again.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pystac
import xarray as xr
import zarr
from rasterio.enums import Resampling
from rasterio.warp import reproject
from rasterio.windows import Window, from_bounds
from rasterio.windows import transform as window_transform

from garissa_flood.config import Config
from garissa_flood.grid import Grid
from garissa_flood.remote import open_raster, read_aligned, read_warped

log = logging.getLogger(__name__)
CHUNK = 1024
ATTRS = {"crs": "EPSG:4326", "grid": "Digital Earth Africa Sentinel-1 RTC, 0.0002 degrees"}


def sha256(*arrays: np.ndarray) -> str:
    h = hashlib.sha256()
    for a in arrays:
        h.update(np.ascontiguousarray(a).tobytes())
    return h.hexdigest()


def read_manifest(path: Path) -> dict:
    return json.loads(path.read_text()) if path.exists() else {}


def write_manifest(path: Path, manifest: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(manifest, indent=2, sort_keys=True))
    os.replace(tmp, path)


def create_cube(path: Path, grid: Grid, dates: list[str], variables: dict[str, tuple[str, object]]) -> None:
    """An empty cube with one slot per date. Kept if it already matches, recreated if the layout changed."""
    if path.exists():
        with xr.open_zarr(path) as old:
            same = (list(old.time.dt.strftime("%Y-%m-%d").values) == dates and set(old.data_vars) == set(variables)
                    and old.sizes["y"] == grid.height and old.sizes["x"] == grid.width
                    and np.allclose([old.x[0], old.y[0]], [grid.lons[0], grid.lats[0]]))
        if same:
            return
    root = zarr.open_group(path, mode="w")
    root.attrs.update(ATTRS)
    for name, (dtype, fill) in variables.items():
        root.create_array(name, shape=(len(dates), *grid.shape), chunks=(1, CHUNK, CHUNK), dtype=dtype,
                          fill_value=fill, dimension_names=("time", "y", "x"))
    t = root.create_array("time", data=np.array(dates, "datetime64[D]").astype("int64"), dimension_names=("time",))
    t.attrs.update({"units": "days since 1970-01-01", "calendar": "proleptic_gregorian"})
    root.create_array("y", data=grid.lats, dimension_names=("y",))
    root.create_array("x", data=grid.lons, dimension_names=("x",))
    zarr.consolidate_metadata(root.store)
    path.with_suffix(".manifest.json").unlink(missing_ok=True)


def _fill(path: Path, dates: list[str], items: dict[str, pystac.Item], kind: str, assets: list[str], read) -> dict:
    """Run `read(item)` for each incomplete date, three at a time, and write each result as it arrives."""
    mpath = path.with_suffix(".manifest.json")
    manifest = read_manifest(mpath)
    root = zarr.open_group(path, mode="r+")
    etags = {d: {a: items[f"{kind}_{d}"].assets[a].extra_fields["s3:etag"] for a in assets} for d in dates}
    todo = [d for d in dates if manifest.get(d, {}).get("etags") != etags[d]]
    log.info("%s: %d dates to read, %d already in the cube", kind, len(todo), len(dates) - len(todo))

    def one(d: str) -> tuple[str, str]:
        arrays = read(items[f"{kind}_{d}"])
        for name, a in arrays.items():
            root[name][dates.index(d)] = a           # one time slot is its own set of chunks
        return d, sha256(*[arrays[k] for k in sorted(arrays)])

    with ThreadPoolExecutor(3) as pool:
        for job in as_completed([pool.submit(one, d) for d in todo]):
            d, digest = job.result()
            manifest[d] = {"etags": etags[d], "sha256": digest}
            write_manifest(mpath, manifest)          # written last, so a crash leaves the date to be redone
            log.info("%s %s written", kind, d)
    return manifest


def radar(cfg: Config, items: dict[str, pystac.Item]) -> dict:
    grid, dates, path = cfg.grid, cfg.radar_dates, cfg.path("cubes", "s1.zarr")
    create_cube(path, grid, dates, {"vv": ("float32", np.nan), "vh": ("float32", np.nan)})

    def read(item: pystac.Item) -> dict[str, np.ndarray]:
        with ThreadPoolExecutor(3) as pool:
            vv, vh, mask = pool.map(lambda b: read_aligned(item.assets[b].href, grid), ("vv", "vh", "mask"))
        good = (mask == 1) & (vv > 0) & (vh > 0)       # mask: 0 no data, 1 valid, 2 layover or shadow
        return {"vv": np.where(good, vv, np.nan).astype("float32"), "vh": np.where(good, vh, np.nan).astype("float32")}
    return _fill(path, dates, items, "s1", ["vv", "vh", "mask"], read)


def optical(cfg: Config, items: dict[str, pystac.Item]) -> dict:
    grid, dates, path = cfg.grid, sorted(cfg.raw["optical"]["scenes"]), cfg.path("cubes", "s2.zarr")
    create_cube(path, grid, dates, {"mndwi": ("float32", np.nan), "scl": ("uint8", 0)})

    def read(item: pystac.Item) -> dict[str, np.ndarray]:
        jobs = [("green", Resampling.average), ("swir16", Resampling.average), ("scl", Resampling.nearest)]
        with ThreadPoolExecutor(3) as pool:
            g, s, scl = pool.map(lambda j: read_warped(item.assets[j[0]].href, grid, j[1]), jobs)
        g, s = g.astype("float32"), s.astype("float32")
        with np.errstate(divide="ignore", invalid="ignore"):
            mndwi = np.where((g > 0) & (s > 0), (g - s) / (g + s), np.nan)
        return {"mndwi": mndwi.astype("float32"), "scl": scl.astype("uint8")}
    return _fill(path, dates, items, "s2", ["green", "swir16", "scl"], read)


def whole_pixels(win: Window) -> Window:
    """The smallest window of whole source pixels that covers `win`."""
    c0, r0 = math.floor(win.col_off), math.floor(win.row_off)
    return Window(c0, r0, math.ceil(win.col_off + win.width) - c0, math.ceil(win.row_off + win.height) - r0)


def population_on_grid(people: np.ndarray, src_transform, grid: Grid) -> np.ndarray:
    """Move a count raster to the grid by the centre of each source pixel, so no person is lost or doubled."""
    out = np.zeros(grid.shape, "float64")
    r, c = np.nonzero(np.nan_to_num(people) > 0)
    lon = src_transform.c + (c + 0.5) * src_transform.a
    lat = src_transform.f + (r + 0.5) * src_transform.e
    row = np.floor((grid.north - lat) / grid.res).astype(int)
    col = np.floor((lon - grid.west) / grid.res).astype(int)
    ok = (row >= 0) & (row < grid.height) & (col >= 0) & (col < grid.width)
    np.add.at(out, (row[ok], col[ok]), people[r[ok], c[ok]])
    return out


def static(cfg: Config) -> dict:
    grid, s, path = cfg.grid, cfg.raw["static"], cfg.path("cubes", "static.zarr")
    mpath = path.with_suffix(".manifest.json")
    want = {k: str(s[k]) for k in ("worldcover", "cropland_class", "dem", "hrsl_vrt", "jrc_occurrence")}
    want["grid"] = repr(grid)
    done = read_manifest(mpath)
    if done.get("sources") == want:
        log.info("static layers already present")
        return done
    with open_raster(s["worldcover"]) as ds:            # 10 m classes -> share of each pixel that is cropland
        win = from_bounds(*grid.bounds, transform=ds.transform)
        crop10 = (ds.read(1, window=win, boundless=True, fill_value=0) == s["cropland_class"]).astype("float32")
        t10 = window_transform(win, ds.transform)
    crop = np.zeros(grid.shape, "float32")
    reproject(crop10, crop, src_transform=t10, src_crs="EPSG:4326", dst_transform=grid.transform,
              dst_crs="EPSG:4326", resampling=Resampling.average)
    dem = read_warped(s["dem"], grid, Resampling.bilinear).astype("float32")
    occ = read_warped(s["jrc_occurrence"], grid, Resampling.nearest, nodata=255)
    with open_raster(s["hrsl_vrt"]) as ds:
        win = whole_pixels(from_bounds(*grid.bounds, transform=ds.transform))
        people = ds.read(1, window=win, masked=True).filled(0).astype("float64")
        pop = population_on_grid(people, window_transform(win, ds.transform), grid)
    xr.Dataset({"cropland": (("y", "x"), crop), "dem": (("y", "x"), dem), "population": (("y", "x"), pop),
                "water_occurrence": (("y", "x"), occ)},
               coords={"y": grid.lats, "x": grid.lons}, attrs=ATTRS).chunk(CHUNK).to_zarr(path, mode="w")
    done = {"sources": want, "sha256": {"cropland": sha256(crop), "dem": sha256(dem), "population": sha256(pop),
                                        "water_occurrence": sha256(occ)},
            "population_total": float(pop.sum())}
    write_manifest(mpath, done)
    return done

