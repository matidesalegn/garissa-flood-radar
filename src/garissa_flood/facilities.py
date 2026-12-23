"""Health facilities from Overture Maps: read by bounding box, cleaned, and merged when two records are one place."""
from __future__ import annotations

import logging
import os
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pyarrow.compute as pc
import pyarrow.dataset as ds
import pyarrow.fs as pafs
import shapely
from scipy.spatial import cKDTree

from garissa_flood.config import Config

log = logging.getLogger(__name__)
BUCKET = "overturemaps-us-west-2"
HOSPITAL = {"hospital", "specialty_hospital", "emergency_or_urgent_care_facility"}
PRIMARY = {"health_care", "outpatient_care_facility", "medical_service", "primary_care_or_general_clinic",
           "pediatric_clinic", "walk_in_clinic", "reproductive_perinatal_and_womens_care", "clinic", "doctors"}
METRIC = "EPSG:32737"          # UTM zone 37 south


def level(category: str | None) -> str | None:
    if category in HOSPITAL:
        return "hospital"
    return "clinic or health centre" if category in PRIMARY else None


def _s3() -> pafs.S3FileSystem:
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    return pafs.S3FileSystem(anonymous=True, region="us-west-2", **({"proxy_options": proxy} if proxy else {}))


def fetch(cfg: Config, fs: pafs.FileSystem | None = None) -> Path:
    """Health records of the analysis area, as published. Only matching row groups are read."""
    out = cfg.path("reference", f"overture_health_{cfg.raw['static']['overture_release']}.parquet")
    if out.exists():
        return out
    fs = fs or _s3()
    w, s, e, n = cfg.grid.bounds
    box = ((pc.field("bbox", "xmin") <= e) & (pc.field("bbox", "xmax") >= w)
           & (pc.field("bbox", "ymin") <= n) & (pc.field("bbox", "ymax") >= s))
    root = f"{BUCKET}/release/{cfg.raw['static']['overture_release']}"

    def table(theme: str, typ: str, columns: list[str], flt) -> pd.DataFrame:
        d = ds.dataset(f"{root}/theme={theme}/type={typ}/", filesystem=fs, format="parquet")
        return d.to_table(columns=columns, filter=flt).to_pandas()
    places = table("places", "place", ["id", "geometry", "names", "basic_category", "confidence"], box)
    grounds = table("base", "land_use", ["id", "geometry", "names", "class"], box & (pc.field("subtype") == "medical"))
    rows = pd.concat([
        places.rename(columns={"basic_category": "category"}).assign(source="overture_places"),
        grounds.rename(columns={"class": "category"}).assign(source="openstreetmap", confidence=1.0),
    ], ignore_index=True)
    rows["name"] = [(x or {}).get("primary") for x in rows.pop("names")]
    rows["level"] = [level(c) for c in rows.category]
    log.info("overture: %d places and %d medical areas in the box, %d are health facilities",
             len(places), len(grounds), int(rows.level.notna().sum()))
    rows = rows[rows.level.notna()]
    g = gpd.GeoDataFrame(rows, geometry=shapely.from_wkb(rows.geometry.to_numpy()), crs="EPSG:4326")
    g.to_parquet(out)
    return out


def merge_duplicates(g: gpd.GeoDataFrame, radius_m: float) -> gpd.GeoDataFrame:
    """Keep one record per place. Mapped grounds win over points, then higher confidence, then a stable id."""
    if g.empty:
        return g
    g = g.assign(_osm=(g.source == "openstreetmap"))
    g = g.sort_values(["_osm", "confidence", "id"], ascending=[False, False, True], ignore_index=True)
    pts = g.geometry.to_crs(METRIC).centroid
    tree = cKDTree(np.c_[pts.x, pts.y])
    gone = np.zeros(len(g), bool)
    for i, near in enumerate(tree.query_ball_point(tree.data, radius_m)):
        if not gone[i]:
            gone[[j for j in near if j > i]] = True
    return g[~gone].drop(columns="_osm").reset_index(drop=True)


def load(cfg: Config) -> gpd.GeoDataFrame:
    e = cfg.raw["exposure"]
    g = gpd.read_parquet(fetch(cfg))
    w, s, ea, n = cfg.grid.bounds
    g = g[g.confidence >= e["facility_min_confidence"]]
    g = merge_duplicates(g, e["facility_dedup_m"])
    c = g.geometry.to_crs(METRIC).centroid.to_crs("EPSG:4326")
    return g[(c.x >= w) & (c.x < ea) & (c.y > s) & (c.y <= n)].reset_index(drop=True)
