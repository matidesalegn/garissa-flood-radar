"""A tiny synthetic valley: a river, a planted flood, cloud, cropland, people and clinics. No network."""
from __future__ import annotations

import zipfile
from datetime import UTC, datetime
from pathlib import Path

import geopandas as gpd
import numpy as np
import pystac
import pytest
import rasterio
import yaml
from rasterio.transform import from_origin
from shapely.geometry import Point

from garissa_flood.config import Config, validate

BBOX = [39.60, -0.50, 39.66, -0.44]          # 300 x 300 pixels
RIVER = (slice(None), slice(140, 146))
FLOOD = (slice(100, 180), slice(150, 200))    # 80 x 50 pixels next to the river
EVENT, OPTICAL = "2024-05-08", "2024-05-14"


def write_tif(path: Path, a: np.ndarray, west: float, north: float, res: float, nodata=None) -> str:
    with rasterio.open(path, "w", driver="GTiff", width=a.shape[1], height=a.shape[0], count=1, dtype=a.dtype,
                       crs="EPSG:4326", transform=from_origin(west, north, res, res), nodata=nodata) as ds:
        ds.write(a, 1)
    return str(path)


def _item(root: Path, kind: str, date: str, bands: dict[str, np.ndarray]) -> pystac.Item:
    item = pystac.Item(f"{kind}_{date}", None, None, datetime.fromisoformat(date).replace(tzinfo=UTC), {})
    for name, a in bands.items():
        # A wider tile than the study area, so the windowed read is exercised.
        big = np.zeros((400, 400), a.dtype)
        big[50:350, 50:350] = a
        href = write_tif(root / f"{kind}_{date}_{name}.tif", big, 39.59, -0.43, 0.0002)
        item.add_asset(name, pystac.Asset(href, extra_fields={"s3:etag": f"{date}{name}", "file:size": 1}))
    return item


@pytest.fixture(scope="session")
def world(tmp_path_factory) -> tuple[Config, dict[str, pystac.Item]]:
    root = tmp_path_factory.mktemp("world")
    rng = np.random.default_rng(7)
    raw = yaml.safe_load(Path("config/pipeline.yaml").read_text())
    raw["area"]["bbox"] = BBOX
    raw["radar"]["event_dates"] = ["2024-04-02", EVENT]
    raw["optical"]["scenes"] = {OPTICAL: "synthetic"}
    raw["calibration"].update(split_latitude=-0.47, pairs=[[EVENT, OPTICAL]])
    raw["validation"]["pairs"] = [[EVENT, OPTICAL]]
    raw["exposure"].update(flood_window=[EVENT, EVENT], optical_dates=[OPTICAL])
    shape = (300, 300)

    def speckle(db: np.ndarray) -> np.ndarray:
        return (10 ** (db / 10) * rng.gamma(12, 1 / 12, shape)).astype("float32")     # 12 looks, unit mean

    items = {}
    for d in [*raw["radar"]["baseline_dates"], *raw["radar"]["event_dates"]]:
        vv, vh = np.full(shape, -9.0), np.full(shape, -15.0)
        vv[RIVER], vh[RIVER] = -20, -27
        if d == EVENT:
            vv[FLOOD], vh[FLOOD] = -20, -27
        mask = np.ones(shape, "uint8")
        mask[:2] = 0                                                                  # a strip with no data
        items[f"s1_{d}"] = _item(root, "s1", d, {"vv": speckle(vv), "vh": speckle(vh), "mask": mask})
    green, swir, scl = np.full(shape, 800, "uint16"), np.full(shape, 2000, "uint16"), np.full(shape, 5, "uint8")
    for w in (RIVER, FLOOD):
        green[w], swir[w], scl[w] = 1200, 300, 6
    scl[100:120, 150:200] = 9                                                         # cloud over part of the flood
    items[f"s2_{OPTICAL}"] = _item(root, "s2", OPTICAL, {"green": green, "swir16": swir, "scl": scl})

    occ = np.zeros(shape, "uint8")
    occ[RIVER] = 90
    crop = np.full((600, 600), 30, "uint8")
    crop[200:360, 300:350] = 40                      # 10 m classes: cropland covers the left half of the flood
    dem = np.full(shape, 100, "float32")
    dem[:, 250:] = 130                               # a terrace the floodplain must not climb
    people = np.zeros(shape, "float64")
    people[150, 160], people[150, 230], people[10, 10] = 40, 25, 5
    w, n = BBOX[0], BBOX[3]
    raw["static"].update(
        worldcover=write_tif(root / "wc.tif", crop, w, n, 0.0001), dem=write_tif(root / "dem.tif", dem, w, n, 0.0002),
        jrc_occurrence=write_tif(root / "occ.tif", occ, w, n, 0.0002, nodata=255),
        hrsl_vrt=write_tif(root / "pop.tif", people, w, n, 0.0002))
    validate(raw)
    cfg = Config(raw, root / "data")

    def at(row: int, col: int) -> Point:
        return Point(w + (col + 0.5) * 0.0002, n - (row + 0.5) * 0.0002)
    gpd.GeoDataFrame(
        {"id": ["a", "b", "c", "d"], "category": ["hospital"] * 4, "confidence": [0.9, 0.7, 0.9, 0.2],
         "source": ["overture_places"] * 4, "name": ["In water", "Same place", "Dry", "Unsure"],
         "level": ["hospital"] * 4},
        geometry=[at(150, 170), at(151, 172), at(20, 20), at(200, 20)], crs="EPSG:4326",
    ).to_parquet(cfg.path("reference", f"overture_health_{raw['static']['overture_release']}.parquet"))
    return cfg, items


def flood_truth() -> np.ndarray:
    m = np.zeros((300, 300), bool)
    m[FLOOD] = True
    return m


def unosat_zip(tmp_path, layers: dict[str, object]):
    path = tmp_path / "u.zip"
    with zipfile.ZipFile(path, "w") as z:
        for name, geom in layers.items():
            d = tmp_path / name
            d.mkdir()
            gpd.GeoDataFrame({"k": [1]}, geometry=[geom], crs="EPSG:4326").to_file(d / f"{name}.shp")
            for f in d.iterdir():
                z.write(f, f"pkg/{f.name}")
    return path
