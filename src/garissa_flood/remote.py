"""Reading public cloud-optimised rasters: only the blocks a window needs, no account, no download."""
from __future__ import annotations

import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET  # noqa: S405 (listing from the pinned bucket)
from contextlib import contextmanager

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.vrt import WarpedVRT
from rasterio.windows import Window, from_bounds

from garissa_flood.grid import Grid

_GDAL = {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    "GDAL_HTTP_MERGE_CONSECUTIVE_RANGES": "YES",
    "GDAL_HTTP_MAX_RETRY": 5,
    "GDAL_HTTP_RETRY_DELAY": 1,
    "GDAL_HTTP_TIMEOUT": 120,
    "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif,.vrt",
}


@contextmanager
def open_raster(href: str):
    """Open a local path or an https URL."""
    src = f"/vsicurl/{href}" if href.startswith("https://") else href
    with rasterio.Env(**_GDAL), rasterio.open(src) as ds:
        yield ds


def read_aligned(href: str, grid: Grid) -> np.ndarray:
    """Read a raster that is already on the analysis grid. Refuses to resample silently."""
    with open_raster(href) as ds:
        win = from_bounds(*grid.bounds, transform=ds.transform)
        snapped = Window(round(win.col_off), round(win.row_off), round(win.width), round(win.height))
        off = max(abs(win.col_off - snapped.col_off), abs(win.row_off - snapped.row_off),
                  abs(win.width - snapped.width), abs(win.height - snapped.height))
        if off > 0.01 or (snapped.height, snapped.width) != grid.shape:
            raise ValueError(f"{href} is not on the analysis grid (offset {off:.3f} px)")
        if (snapped.col_off < 0 or snapped.row_off < 0 or snapped.col_off + snapped.width > ds.width
                or snapped.row_off + snapped.height > ds.height):
            raise ValueError(f"{href} does not cover the analysis area")
        return ds.read(1, window=snapped)


def read_warped(href: str, grid: Grid, resampling: Resampling, nodata: float | None = None) -> np.ndarray:
    """Read a raster on another grid, resampled onto the analysis grid."""
    with open_raster(href) as ds, WarpedVRT(
        ds, crs="EPSG:4326", transform=grid.transform, width=grid.width, height=grid.height,
        resampling=resampling, nodata=nodata if nodata is not None else ds.nodata) as vrt:
        return vrt.read(1)


def list_objects(bucket_url: str, prefix: str) -> list[dict]:
    """Keys, sizes and ETags under a prefix of a public S3 bucket (ListObjectsV2, no credentials)."""
    out, token = [], None
    while True:
        q = {"list-type": "2", "prefix": prefix} | ({"continuation-token": token} if token else {})
        with urllib.request.urlopen(f"{bucket_url}/?{urllib.parse.urlencode(q)}", timeout=60) as r:  # noqa: S310
            root = ET.fromstring(r.read())  # noqa: S314
        ns = {"s": root.tag.split("}")[0].strip("{")}
        out += [{"key": c.findtext("s:Key", namespaces=ns), "size": int(c.findtext("s:Size", namespaces=ns)),
                 "etag": c.findtext("s:ETag", namespaces=ns).strip('"')}
                for c in root.findall("s:Contents", ns)]
        token = root.findtext("s:NextContinuationToken", namespaces=ns)
        if not token:
            return out
