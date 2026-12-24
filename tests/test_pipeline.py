"""The whole pipeline on the synthetic valley, twice."""
from __future__ import annotations

import json

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
import rasterio
import xarray as xr
from conftest import EVENT, FLOOD, flood_truth, unosat_zip
from shapely.geometry import box

from garissa_flood import detect, evaluate, export, exposure, ingest, maps, quality


@pytest.fixture(scope="module")
def built(world):
    cfg, items = world
    ingest.static(cfg)
    ingest.radar(cfg, items)
    ingest.optical(cfg, items)
    maps.features(cfg)
    km2 = maps.flood_maps(cfg)
    return cfg, items, km2, exposure.run(cfg)


def test_planted_flood_is_found(built):
    cfg, _, km2, _ = built
    s = evaluate.scores(maps.Scene(cfg).radar_flood(EVENT), flood_truth(), np.ones(cfg.grid.shape, bool), cfg.grid)
    assert s["precision"] > 0.95 and s["recall"] > 0.95
    assert km2["2024-04-02"] == 0


def test_blocks_give_the_same_answer_as_the_whole_image(built):
    cfg = built[0]
    s1 = xr.open_zarr(cfg.path("cubes", "s1.zarr"))
    want = detect.smooth_db(s1.vv.sel(time=EVENT).values, 3)
    np.testing.assert_allclose(maps.Scene(cfg).feat.vv.sel(time=EVENT).values, want, rtol=1e-5)


def test_missing_radar_strip_is_not_flood(built):
    s = maps.Scene(built[0])
    assert np.isnan(s.bands(EVENT)[0][:2]).all() and not s.radar_flood(EVENT)[:2].any()


def test_optical_map_skips_cloud(built):
    flood, clear = maps.Scene(built[0]).optical_flood("2024-05-14")
    assert not clear[100:120, 150:200].any() and not flood[100:125, 150:200].any()
    assert flood[130:180, 150:200].all()


def test_exposure_counts_the_planted_people_and_cropland(built):
    cfg, _, _, out = built
    e = out["largest_extent"]
    assert e["either"]["people"] == pytest.approx(40)
    truth = np.zeros(cfg.grid.shape, bool)
    truth[FLOOD[0], 150:175] = True
    assert e["either"]["cropland_ha"] == pytest.approx(cfg.grid.area_km2(truth) * 100, rel=0.03)
    f = pd.read_parquet(cfg.path("out", "facilities.parquet")).set_index("name")
    assert sorted(f.index) == ["Dry", "In water"]            # duplicate merged, low confidence dropped
    assert f.loc["In water", "either_status"] == "in water" and f.loc["Dry", "either_status"] == "clear"


def test_checks_pass_and_can_fail(built):
    table = quality.run(built[0])
    quality.enforce(table)
    assert not table.set_index("check").loc["enough_mapped_facilities", "ok"]     # a warning, so it does not stop
    table.loc[0, "ok"] = False
    with pytest.raises(SystemExit, match="quality checks failed"):
        quality.enforce(table)


def test_calibration_never_looks_south(built):
    cfg = built[0]
    a = evaluate.calibrate(cfg)
    s = maps.Scene(cfg)
    real = s.optical_flood
    south = cfg.grid.lats[:, None] <= cfg.raw["calibration"]["split_latitude"]
    s.optical_flood = lambda d: (real(d)[0] & ~south, real(d)[1])
    pd.testing.assert_frame_equal(a, evaluate.calibrate(cfg, s))


def test_exports_open_in_other_tools(built, tmp_path):
    cfg = built[0]
    export.run(cfg, tmp_path)
    with rasterio.open(tmp_path / f"radar_{EVENT}.tif") as ds:
        assert set(np.unique(ds.read(1))) <= {0, 1, 2, 255} and ds.crs.to_epsg() == 4326
    with rasterio.open(cfg.path("out", "largest_extent.tif")) as ds:
        assert ds.descriptions == ("radar", "optical") and ds.crs.to_epsg() == 4326
        assert ds.tags(ns="IMAGE_STRUCTURE")["LAYOUT"] == "COG"
    assert set(gpd.read_parquet(cfg.path("out", "largest_extent.parquet"))["map"]) == {"radar", "optical"}


def test_unosat_scores_come_from_the_finished_maps(built, tmp_path):
    cfg = built[0]
    export.run(cfg, tmp_path)
    cfg.raw["validation"]["unosat_pairs"] = [[EVENT, "2024-05-14"]]
    cfg.raw["validation"]["unosat"] = {"2024-05-14": {"url": "", "flood": "Flood", "water": "Water", "area": "Area",
                                                      "cloud": "Cloud"}}
    w, n, r = cfg.grid.west, cfg.grid.north, cfg.grid.res
    flood = box(w + 150 * r, n - 180 * r, w + 200 * r, n - 100 * r)          # the planted flood
    area = box(w + 100 * r, n - 200 * r, w + 230 * r, n - 80 * r)
    more = box(w + 110 * r, n - 180 * r, w + 200 * r, n - 100 * r)           # the same with other water beside it
    cloud = box(w + 150 * r, n - 180 * r, w + 175 * r, n - 100 * r)          # hides half of the flood from the UN
    unosat_zip(tmp_path, {"Flood": flood, "Water": more, "Area": area, "Cloud": cloud}).rename(
        cfg.path("reference", "unosat_2024-05-14.zip"))
    both = evaluate.against_unosat(cfg, tmp_path).set_index("map")
    t, all_water = both[both.un_layer == "flood"], both[both.un_layer == "water"]
    assert t.loc["radar", "f1"] > 0.95 and t.loc["optical", "f1"] > 0.95
    assert t.loc["optical", "checked_km2"] < t.loc["radar", "checked_km2"]      # cloud is not scored
    assert all_water.loc["radar", "recall"] < 0.7 < t.loc["radar", "recall"]    # the layers are not mixed up
    assert t.loc["radar", "under_un_cloud_km2"] == pytest.approx(t.loc["radar", "radar_km2"] / 2, rel=0.1)


def test_a_rerun_reads_nothing_and_changes_nothing(built, monkeypatch):
    cfg, items, km2, out = built
    before = cfg.path("cubes", "s1.manifest.json").read_text()

    def refuse(*_a, **_k):
        raise AssertionError("a finished date was read again")
    for name in ("read_aligned", "read_warped", "open_raster"):
        monkeypatch.setattr(ingest, name, refuse)
    ingest.static(cfg)
    ingest.radar(cfg, items)
    ingest.optical(cfg, items)
    assert cfg.path("cubes", "s1.manifest.json").read_text() == before
    assert maps.flood_maps(cfg) == km2
    assert json.dumps(exposure.run(cfg)) == json.dumps(out)


def test_a_changed_source_is_read_again(built, monkeypatch):
    cfg, items, _, _ = built
    seen = []
    real = ingest.read_aligned
    monkeypatch.setattr(ingest, "read_aligned", lambda h, g: seen.append(h) or real(h, g))
    items[f"s1_{EVENT}"].assets["vv"].extra_fields["s3:etag"] = "new"
    ingest.radar(cfg, items)
    assert len(seen) == 3 and all(EVENT in h for h in seen)
