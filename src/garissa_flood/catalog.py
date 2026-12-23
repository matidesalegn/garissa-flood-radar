"""A small STAC catalogue of every scene the project uses, each file pinned by size and ETag.

The catalogue is committed. `verify` compares it with the public buckets, so a silently
reprocessed or missing file stops the run instead of changing the results.
"""
from __future__ import annotations

import json
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import pystac

from garissa_flood.config import Config
from garissa_flood.remote import list_objects

RADAR_BANDS = {"vv": "VV", "vh": "VH", "mask": "MASK"}
OPTICAL_BANDS = {"green": "B03", "swir16": "B11", "scl": "SCL", "visual": "TCI"}


def _get_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=60) as r:  # noqa: S310 (public bucket from the config)
        return json.load(r)


def _box(b: list[float]) -> dict:
    w, s, e, n = b
    return {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}


def pick(objects: list[dict], suffix: str) -> dict:
    hits = [o for o in objects if o["key"].endswith(suffix)]
    if len(hits) != 1:
        raise ValueError(f"expected one file ending {suffix}, found {len(hits)}")
    return hits[0]


def _add(item: pystac.Item, name: str, bucket: str, obj: dict) -> None:
    item.add_asset(name, pystac.Asset(
        href=f"{bucket}/{obj['key']}", media_type=pystac.MediaType.COG, roles=["data"],
        extra_fields={"file:size": obj["size"], "s3:etag": obj["etag"]}))


def radar_item(cfg: Config, date: str) -> pystac.Item:
    r = cfg.raw["radar"]
    objs = list_objects(r["bucket_url"], f"{r['prefix']}/{r['tile']}/{date.replace('-', '/')}/")
    meta = _get_json(f"{r['bucket_url']}/{pick(objs, '_metadata.json')['key']}")
    p = meta["properties"]
    if p["sat:relative_orbit"] != r["relative_orbit"]:
        raise ValueError(f"{date}: relative orbit {p['sat:relative_orbit']}, expected {r['relative_orbit']}")
    keep = ("platform", "sat:orbit_state", "sat:relative_orbit", "sat:absolute_orbit", "sar:instrument_mode")
    item = pystac.Item(f"s1_{date}", _box(meta["bbox"]), meta["bbox"],
                       datetime.fromisoformat(p["datetime"]), {k: p[k] for k in keep})
    for name, band in RADAR_BANDS.items():
        _add(item, name, r["bucket_url"], pick(objs, f"_{band}.tif"))
    return item


def optical_item(cfg: Config, date: str, scene: str) -> pystac.Item:
    o = cfg.raw["optical"]
    y, m, _ = date.split("-")
    base = f"{o['prefix']}/{y}/{int(m)}/{scene}/"
    objs = list_objects(o["bucket_url"], base)
    meta = _get_json(f"{o['bucket_url']}/{base}{scene}.json")
    p = meta["properties"]
    if not p.get("earthsearch:boa_offset_applied"):
        raise ValueError(f"{scene}: the reflectance offset is not applied in this file")
    item = pystac.Item(f"s2_{date}", _box(meta["bbox"]), meta["bbox"], datetime.fromisoformat(p["datetime"]),
                       {"platform": p["platform"], "eo:cloud_cover": p["eo:cloud_cover"], "scene": scene})
    for name, band in OPTICAL_BANDS.items():
        _add(item, name, o["bucket_url"], pick(objs, f"/{band}.tif"))
    return item


def build(cfg: Config, out: Path) -> pystac.Catalog:
    cat = pystac.Catalog("garissa-flood-radar", "Scenes used to map the April to May 2024 flood at Garissa.")
    sar = pystac.Catalog("sentinel-1-rtc", "Digital Earth Africa Sentinel-1 terrain-corrected backscatter.")
    opt = pystac.Catalog("sentinel-2-l2a", "Sentinel-2 L2A cloud-optimised files, used to check the radar.")
    cat.add_children([sar, opt])
    with ThreadPoolExecutor(8) as pool:
        sar.add_items(list(pool.map(lambda d: radar_item(cfg, d), cfg.radar_dates)))
        opt.add_items(list(pool.map(lambda kv: optical_item(cfg, *kv), sorted(cfg.raw["optical"]["scenes"].items()))))
    cat.normalize_and_save(str(out), pystac.CatalogType.SELF_CONTAINED)
    return cat


def load_items(path: Path) -> dict[str, pystac.Item]:
    cat = pystac.Catalog.from_file(str(path / "catalog.json"))
    return {i.id: i for i in cat.get_items(recursive=True)}


def verify(items: dict[str, pystac.Item]) -> list[str]:
    """Differences between the committed catalogue and the buckets; empty when nothing changed."""
    def one(item: pystac.Item) -> list[str]:
        href = item.assets["vv" if item.id.startswith("s1_") else "green"].href
        bucket, _, key = href.partition(".amazonaws.com/")
        live = {o["key"]: o for o in list_objects(f"{bucket}.amazonaws.com", key.rsplit("/", 1)[0] + "/")}
        out = []
        for name, a in item.assets.items():
            now = live.get(a.href.partition(".amazonaws.com/")[2])
            if now is None:
                out.append(f"{item.id}/{name}: missing")
            elif (now["etag"], now["size"]) != (a.extra_fields["s3:etag"], a.extra_fields["file:size"]):
                out.append(f"{item.id}/{name}: changed")
        return out
    with ThreadPoolExecutor(8) as pool:
        return [d for ds in pool.map(one, items.values()) for d in ds]
