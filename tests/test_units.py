from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
import pyproj
import pytest
import yaml
from conftest import unosat_zip, write_tif
from shapely.geometry import Point, box

from garissa_flood import catalog, config, detect, evaluate, export, exposure, facilities, ingest, remote, report
from garissa_flood.grid import Grid

GRID = Grid.from_bbox([39.60, -0.50, 39.62, -0.48], 0.0002)


# --- grid -------------------------------------------------------------------

def test_grid_snaps_to_the_radar_pixels():
    assert (GRID.width, GRID.height) == (100, 100)
    g = Grid.from_bbox([39.60007, -0.49993, 39.61993, -0.48007], 0.0002)
    assert g == GRID                                      # partial pixels are included, never cut


def test_pixel_area_matches_the_ellipsoid():
    geod = pyproj.Geod(ellps="WGS84")
    w, s, _, _ = GRID.bounds
    ring = box(w, s, w + GRID.res, s + GRID.res)
    assert GRID.pixel_area_m2()[-1, 0] == pytest.approx(abs(geod.geometry_area_perimeter(ring)[0]), rel=1e-5)


# --- reading ----------------------------------------------------------------

def test_aligned_read_returns_the_right_window(tmp_path):
    a = np.arange(200 * 200, dtype="float32").reshape(200, 200)
    href = write_tif(tmp_path / "a.tif", a, 39.59, -0.47, 0.0002)
    np.testing.assert_array_equal(remote.read_aligned(href, GRID), a[50:150, 50:150])


@pytest.mark.parametrize(("west", "why"), [(39.59005, "not on the analysis grid"), (39.61, "does not cover")])
def test_aligned_read_refuses_to_guess(tmp_path, west, why):
    href = write_tif(tmp_path / "a.tif", np.ones((200, 200), "float32"), west, -0.47, 0.0002)
    with pytest.raises(ValueError, match=why):
        remote.read_aligned(href, GRID)


def test_population_is_conserved_when_moved_to_the_grid():
    from rasterio.transform import from_origin
    people = np.random.default_rng(1).random((72, 72))
    out = ingest.population_on_grid(people, from_origin(39.60, -0.48, 1 / 3600, 1 / 3600), GRID)
    assert out.sum() == pytest.approx(people.sum())


def test_catalogue_needs_exactly_one_file_per_band():
    with pytest.raises(ValueError, match="found 2"):
        catalog.pick([{"key": "x_VV.tif"}, {"key": "y_VV.tif"}], "_VV.tif")


# --- the flood rule ---------------------------------------------------------

def test_smoothing_averages_power_and_skips_gaps():
    p = np.full((5, 5), 0.1, "float32")
    p[2, 2] = np.nan
    db = detect.smooth_db(p, 3)
    assert np.isnan(db[2, 2])
    np.testing.assert_allclose(db[np.isfinite(db)], -10, atol=1e-5)
    p[2, 2] = 1.0
    assert detect.smooth_db(p, 3)[2, 2] == pytest.approx(10 * np.log10((8 * 0.1 + 1) / 9))


def test_patches_and_growing():
    m = np.zeros((10, 10), bool)
    m[1:3, 1:3] = True          # 4 px
    m[3, 3] = True              # joined by a corner: 5 px
    m[8, 8] = True              # alone
    assert detect.big_patches(m, 5).sum() == 5
    seed = np.zeros_like(m)
    seed[1, 1] = True
    np.testing.assert_array_equal(detect.grow(seed, m), detect.big_patches(m, 5))
    assert not detect.grow(np.zeros_like(m), m).any()


def _classify(vv, vh, base_vv=-10.0, base_vh=-16.0, **rule):
    shape = (20, 20)
    r = detect.Rule(**{"water_vv_db": -16, "water_vh_db": -21, "min_drop_db": 2, "min_patch_px": 25,
                       "grow_drop_db": 2.5, **rule})
    def full(x):
        return np.full(shape, x, "float32") if np.isscalar(x) else x
    return detect.classify(full(vv), full(vh), full(base_vv), full(base_vh), np.ones(shape, bool),
                           np.zeros(shape, bool), r)


def test_new_water_is_flood_but_ground_that_was_always_dark_is_not():
    assert _classify(-20, -26).all()
    assert not _classify(-20, -26, base_vv=-20, base_vh=-26).any()
    assert not _classify(-10, -16).any()


def test_weak_darkening_counts_only_next_to_sure_water():
    vv, vh = np.full((20, 20), -13.0, "float32"), np.full((20, 20), -19.0, "float32")    # 3 dB drop, not dark enough
    assert not _classify(vv, vh).any()
    vv[:6, :6], vh[:6, :6] = -20, -26
    assert _classify(vv, vh).all()


def test_gaps_are_never_flood():
    vv = np.full((20, 20), -20.0, "float32")
    vv[5:8] = np.nan
    assert not _classify(vv, -26)[5:8].any()


def test_floodplain_uses_height_and_distance():
    river, dem = np.zeros((50, 100), bool), np.zeros((50, 100), "float32")
    river[:, 10:12] = True
    dem[:, 30:40] = 20
    plain = detect.floodplain(river, dem, (22, 22), 40, 10, 1000)
    assert plain[0, 25] and not plain[0, 35] and plain[0, 45] and not plain[0, 60]
    with pytest.raises(ValueError, match="no river"):
        detect.floodplain(~river & False, dem, (22, 22), 40, 10, 1000)


def test_cloud_edges_are_left_out():
    scl = np.full((9, 9), 5, "uint8")
    scl[4, 4] = 9
    assert detect.clear_sky(scl, [5], 2).sum() == 81 - 25


# --- scores -----------------------------------------------------------------

def test_scores_on_a_known_overlap():
    p, r, where = (np.zeros(GRID.shape, bool) for _ in range(3))
    p[0:10, 0:10], r[0:10, 5:20], where[:50] = True, True, True
    s = evaluate.scores(p, r, where, GRID)
    assert s["precision"] == pytest.approx(0.5) and s["recall"] == pytest.approx(1 / 3)
    assert s["f1"] == pytest.approx(0.4) and s["iou"] == pytest.approx(0.25)
    assert s["f1"] == pytest.approx(evaluate.f1_score(p, r, where, GRID))
    assert s["precision_1px"] == pytest.approx(0.6)
    assert np.isnan(evaluate.scores(p, r & False, where, GRID)["recall"])


def test_best_rule_respects_the_false_alarm_limit():
    t = pd.DataFrame({"min_patch_px": [10, 25], "f1_north": [0.9, 0.5], "false_flood_km2": [9.0, 1.0],
                      "allowed": [False, True]}).sort_values(["allowed", "f1_north"], ascending=False)
    assert evaluate.best_rule(t) == {"min_patch_px": 25}
    with pytest.raises(ValueError, match="no rule"):
        evaluate.best_rule(t[~t.allowed])


# The Garissa, Tana and Kenya layers of the real package, as listed on 24 December 2026.
UN_LAYERS = [
    "PL_20240501_AnalysisExtent_Nairobi_Kiambu", "PL_20240501_CloudObstruction_Nairobi_Kiambu",
    "PL_20240501_FloodExtent_Nairobi_Kiambu", "PL_20240505_AffectedRoad_Garissa",
    "PL_20240505_AffectedStructure_Garissa", "PL_20240505_AnalysisExtent_Garissa", "PL_20240505_FloodExtent_Garissa",
    "PL_20240505_WaterExtent_Garissa", "S2_20240429_AnalysisExtent_AlongTanaRiver_GalanaRiver",
    "S2_20240429_AnalysisExtent_Garissa", "S2_20240429_CloudObstruction_AlongTanaRiver_GalanaRiver",
    "S2_20240429_FloodExtent_AlongTanaRiver_GalanaRiver", "S2_20240429_PotentiallyAffectedStructure_Garissa",
    "S2_20240429_WaterExtent_AlongTanaRiver_GalanaRiver", "VIIRS_20240424_20240428_AnalysisExtent_Kenya",
    "VIIRS_20240424_20240428_CloudObstruction_Kenya", "VIIRS_20240424_20240428_MaximumFloodWaterExtent_Kenya"]


def test_each_date_reads_exactly_the_layers_named_in_the_config(tmp_path):
    shapes = {n: box(39.60, -0.50, 39.60 + (i + 1) * 0.001, -0.48) for i, n in enumerate(UN_LAYERS)}
    path = unosat_zip(tmp_path, shapes)
    unosat = config.load("config/pipeline.yaml", tmp_path).raw["validation"]["unosat"]
    assert set(unosat) == {"2024-04-29", "2024-05-05"}
    for date, u in unosat.items():
        names = {k: v for k, v in u.items() if k != "url"}
        assert {"flood", "water", "area"} <= set(names) and all(date.replace("-", "") in v for v in names.values())
        got = evaluate.read_unosat(path, names)
        assert {k: g.geometry.iloc[0].bounds for k, g in got.items()} == {k: shapes[v].bounds for k, v in names.items()}


def test_a_missing_unosat_layer_stops_the_run(tmp_path):
    path = unosat_zip(tmp_path, {"S2_20240429_WaterExtent_Garissa": box(39.60, -0.49, 39.605, -0.485)})
    with pytest.raises(ValueError, match="0 layers named S2_20240429_FloodExtent_Garissa"):
        evaluate.read_unosat(path, {"flood": "S2_20240429_FloodExtent_Garissa"})


# --- exposure ---------------------------------------------------------------

def test_h3_table_loses_nothing():
    rng = np.random.default_rng(3)
    flood, crop, people = rng.random(GRID.shape) > 0.5, rng.random(GRID.shape), rng.random(GRID.shape)
    t = exposure.h3_table({"radar": flood}, np.ones(GRID.shape, bool), crop, people, GRID, 8)
    want = exposure.totals(flood, crop, people, GRID)
    assert t.h3.is_unique
    assert t.radar_flood_ha.sum() / 100 == pytest.approx(want["flood_km2"])
    assert t.radar_cropland_ha.sum() == pytest.approx(want["cropland_ha"])
    assert t.radar_people.sum() == pytest.approx(want["people"])


def test_polygons_keep_the_raster_area():
    m = np.zeros(GRID.shape, bool)
    m[10:20, 10:20], m[20:25, 20:25] = True, True
    g = export.polygons({"radar": m}, GRID.transform)
    area = g.to_crs(facilities.METRIC).area.sum() / 1e6
    assert area == pytest.approx(GRID.area_km2(m), rel=2e-3)      # UTM scale differs by up to 0.04% per axis


def test_duplicate_facilities_keep_the_mapped_ground():
    g = gpd.GeoDataFrame({"id": ["p", "o", "far"], "confidence": [0.99, 1.0, 0.6],
                          "source": ["overture_places", "openstreetmap", "overture_places"]},
                         geometry=[Point(39.61, -0.49), Point(39.6105, -0.49), Point(39.615, -0.49)], crs="EPSG:4326")
    assert set(facilities.merge_duplicates(g, 150).id) == {"o", "far"}


def test_facility_levels():
    assert facilities.level("hospital") == "hospital"
    assert facilities.level("clinic") == "clinic or health centre"
    assert facilities.level("pharmacy") is None and facilities.level(None) is None


# --- config and report ------------------------------------------------------

@pytest.mark.parametrize("change", [
    {"radar": {"baseline_dates": ["2024-04-02"], "event_dates": ["2024-04-02"]}},
    {"radar": {"baseline_dates": ["2024-06-01"], "event_dates": ["2024-04-02"]}},
    {"area": {"bbox": [40, -1, 39, 0]}}])
def test_bad_config_is_refused(change):
    raw = yaml.safe_load(open("config/pipeline.yaml"))
    for k, v in change.items():
        raw[k].update(v)
    with pytest.raises(ValueError):
        config.validate(raw)


def test_markdown_table_shows_missing_scores():
    assert "| a | n/a |" in report.md(pd.DataFrame({"x": ["a"], "y": [np.nan]}))
