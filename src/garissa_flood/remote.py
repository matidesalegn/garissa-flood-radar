"""Reading public cloud-optimised rasters: only the blocks a window needs, no account, no download."""
from __future__ import annotations

import http.client
import logging
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET  # noqa: S405 (listing from the pinned bucket)
import zipfile
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.vrt import WarpedVRT
from rasterio.windows import Window, from_bounds

from garissa_flood.grid import Grid

log = logging.getLogger(__name__)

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


class DownloadError(RuntimeError):
    """A file could not be downloaded whole. The message says what to do."""


def zip_problem(path: Path) -> str | None:
    """Why `path` is not a whole zip, or None when every file inside matches its checksum."""
    try:
        with zipfile.ZipFile(path) as z:
            bad = z.testzip()
    except (zipfile.BadZipFile, EOFError, OSError, zipfile.zlib.error) as e:
        return str(e)
    return f"{bad} is damaged" if bad else None


def _starts_like_zip(path: Path) -> bool:
    with path.open("rb") as fh:
        return fh.read(4) == b"PK\x03\x04"


def _fetch_rest(url: str, part: Path, timeout: float) -> int | None:
    """Add what is missing to `part`. Returns the full size of the file, when the server gives it."""
    have = part.stat().st_size if part.exists() else 0
    req = urllib.request.Request(url, headers={"Range": f"bytes={have}-"} if have else {})  # noqa: S310
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310
        kind = r.headers.get_content_type()
        if kind.startswith("text/"):                               # an error page: keep what we already have
            raise urllib.error.URLError(f"the server sent a web page ({kind}) instead of a zip")
        size = r.headers.get("Content-Length")
        total = int(size) if size else None
        if r.status == 206:
            span = re.fullmatch(r"bytes (\d+)-\d+/(\d+)", r.headers.get("Content-Range", ""))
            if span is None or int(span[1]) != have:
                raise urllib.error.URLError("the server sent another part of the file than the one asked for")
            total = int(span[2])
        with part.open("ab" if r.status == 206 else "wb") as fh:   # a plain 200 is the file from its start
            while chunk := r.read(1 << 20):                        # ends quietly when the connection drops
                fh.write(chunk)
        return total


def download_zip(url: str, dest: Path, tries: int = 5, wait: float = 5, timeout: float = 120) -> Path:
    """Download a zip once, and only accept it whole.

    A dropped connection ends a read without an error, so the size is compared with what the server announced
    and every file in the zip is tested before it takes its final name. A short download is resumed. A bad file
    already in place is repaired or replaced. Gives up after `tries` attempts in a row that add nothing, or when
    the whole file arrives damaged three times.
    """
    part = dest.with_suffix(".part")
    if dest.exists():
        problem = zip_problem(dest)
        if problem is None:
            return dest
        log.warning("%s is not a whole zip (%s), fetching it again", dest.name, problem)
        dest.replace(part)
    if part.exists() and not _starts_like_zip(part):
        part.unlink()                                              # an error page or an empty file: nothing to keep

    def size() -> int:
        return part.stat().st_size if part.exists() else 0

    best, stuck, damaged = size(), 0, 0
    while True:
        arrived = False                                            # does the server say this is all of it?
        try:
            total = _fetch_rest(url, part, timeout)
            arrived = total is None or size() >= total
            why = "" if arrived else f"the connection dropped at {size() / 1e6:.1f} of {total / 1e6:.1f} MB"
        except urllib.error.HTTPError as e:
            why = f"the server answered {e.code} {e.reason}"
            if e.code in (401, 403, 404, 410):
                break
            arrived = e.code == 416                                # nothing after what we have, so test it
        except urllib.error.URLError as e:
            why = str(e.reason)
        except (http.client.HTTPException, OSError) as e:
            why = f"the connection failed: {e}"
        if arrived:
            problem = zip_problem(part)
            if problem is None:
                part.replace(dest)
                log.info("%s is whole (%.1f MB)", dest.name, dest.stat().st_size / 1e6)
                return dest
            why, damaged = f"it arrived damaged ({problem})", damaged + 1
            part.unlink()
            best = stuck = 0
            if damaged == 3:
                break
        elif size() > best:
            best, stuck = size(), 0
        else:
            stuck += 1
            if stuck == tries:
                break
        log.info("%s: %s, trying again", dest.name, why)
        time.sleep(wait)
    raise DownloadError(f"could not download {dest.name}: {why}. Run the same command again to carry on, "
                        f"or save {url} in a browser as {dest}")
