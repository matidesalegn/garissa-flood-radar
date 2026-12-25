"""The results people read: a Markdown summary queried with DuckDB, and three figures."""
from __future__ import annotations

import json
from pathlib import Path

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

from garissa_flood.config import Config  # noqa: E402
from garissa_flood.maps import Scene  # noqa: E402

BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
INK, MUTED, HAIR = "#191919", "#666666", "#e3e3e3"
TOWN = (39.646, -0.453)
plt.rcParams.update({"font.size": 10, "text.color": INK, "axes.edgecolor": HAIR, "axes.labelcolor": MUTED,
                     "xtick.color": MUTED, "ytick.color": MUTED, "axes.titlesize": 11, "axes.titlelocation": "left"})


def md(df: pd.DataFrame, digits: dict[str, int] | None = None) -> str:
    """A small Markdown table."""
    d = digits or {}
    def cell(c, v):
        if isinstance(v, float):
            return "n/a" if np.isnan(v) else f"{v:,.{d.get(c, 2)}f}"
        return str(v)
    head = "| " + " | ".join(df.columns) + " |\n|" + "|".join("---" for _ in df.columns) + "|\n"
    return head + "\n".join("| " + " | ".join(cell(c, v) for c, v in zip(df.columns, r, strict=True)) + " |"
                            for r in df.itertuples(index=False, name=None)) + "\n"


def _window(cfg: Config, west: float, south: float, east: float, north: float):
    g = cfg.grid
    r = slice(round((g.north - north) / g.res), round((g.north - south) / g.res))
    c = slice(round((west - g.west) / g.res), round((east - g.west) / g.res))
    return (r, c), (west, east, south, north)


def _map_axes(ax, extent, title: str) -> None:
    ax.set_title(title)
    ax.set_xticks([])
    ax.set_yticks([])
    west, _, south, north = extent
    km = 5 / 111.32
    ax.plot([west + 0.012, west + 0.012 + km], [south + 0.012] * 2, color=INK, lw=2, solid_capstyle="butt")
    ax.annotate("5 km", (west + 0.012 + km / 2, south + 0.016), ha="center", va="bottom", color=INK, fontsize=9,
                bbox={"facecolor": "white", "edgecolor": "none", "pad": 1, "alpha": 0.8})
    if west < TOWN[0] < extent[1] and south < TOWN[1] < north:
        ax.annotate("Garissa", TOWN, xytext=(16, 0), textcoords="offset points", va="center", color=INK,
                    bbox={"facecolor": "white", "edgecolor": "none", "pad": 1.5, "alpha": 0.8})


def figure_radar(cfg: Config, s: Scene, out: Path) -> None:
    win, ext = _window(cfg, 39.56, -0.62, 39.80, -0.38)
    fig, axes = plt.subplots(1, 2, figsize=(11, 5.9), layout="constrained")
    for ax, d, t in zip(axes, ("2024-03-21", "2024-05-08"), ("21 March 2024, before", "8 May 2024, during the flood"),
                        strict=True):
        ax.imshow(s.bands(d)[0][win], cmap="gray", vmin=-20, vmax=-3, extent=ext, interpolation="antialiased")
        _map_axes(ax, ext, t)
    fig.supxlabel("Smooth water sends the radar pulse away from the satellite, so it looks black.\n"
                  "Contains modified Copernicus Sentinel data 2024, processed by Digital Earth Africa.",
                  fontsize=9, color=MUTED)
    fig.savefig(out / "radar_before_after.png", dpi=130, facecolor="white")
    plt.close(fig)


def figure_agreement(cfg: Config, s: Scene, out: Path) -> None:
    win, ext = _window(cfg, 39.56, -0.76, 39.86, -0.38)
    radar, (opt, clear) = s.radar_flood("2024-05-08"), s.optical_flood("2024-05-14")
    rgb = np.ones((*cfg.grid.shape, 3))
    rgb[~s.plain] = matplotlib.colors.to_rgb("#f0f0f0")
    rgb[s.river] = matplotlib.colors.to_rgb("#9a9a9a")
    for m, c in ((radar & opt, BLUE), (radar & ~opt & clear, ORANGE), (opt & ~radar, AQUA)):
        rgb[m] = matplotlib.colors.to_rgb(c)
    fig, ax = plt.subplots(figsize=(7.2, 8.8), layout="constrained")
    ax.imshow(rgb[win], extent=ext, interpolation="antialiased")
    _map_axes(ax, ext, "Radar on 8 May and optical on 14 May agree on open water")
    ax.legend(handles=[Patch(color=BLUE, label="Both"), Patch(color=AQUA, label="Optical only"),
                       Patch(color=ORANGE, label="Radar only"), Patch(color="#9a9a9a", label="River, not counted"),
                       Patch(color="#f0f0f0", label="Outside the floodplain")],
              loc="upper right", frameon=True, facecolor="white", edgecolor="none", fontsize=9)
    fig.savefig(out / "radar_optical_agreement.png", dpi=130, facecolor="white")
    plt.close(fig)


def figure_timeline(by_date: pd.DataFrame, out: Path) -> None:
    fig, axes = plt.subplots(2, 1, figsize=(8.6, 5.4), sharex=True, sharey=True, layout="constrained")
    for ax, name, color in zip(axes, ("radar", "optical"), (BLUE, AQUA), strict=True):
        d = by_date[(by_date["map"] == name) & (by_date.date >= "2024-04-01")]
        t = pd.to_datetime(d.date)
        ax.bar(t, d.flood_km2, width=2.2, color=color)
        for x, v, share in zip(t, d.flood_km2, d.clear_share, strict=True):
            note = f"{v:.0f}" if np.isnan(share) else f"{v:.0f}\n({share:.0%} clear)"
            ax.annotate(note, (x, v), xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontsize=8,
                        color=INK)
        ax.set_title("Radar, sees through cloud" if name == "radar" else "Optical, only where the sky was clear")
        ax.set_ylabel("Flooded, km²")
        ax.spines[["top", "right"]].set_visible(False)
        ax.yaxis.grid(True, color=HAIR, lw=1)
        ax.set_axisbelow(True)
        ax.tick_params(length=0)
    axes[0].set_ylim(0, 125)
    axes[1].xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%-d %b"))
    axes[1].xaxis.set_major_locator(matplotlib.dates.DayLocator(bymonthday=(1, 15)))
    fig.savefig(out / "flood_by_date.png", dpi=130, facecolor="white")
    plt.close(fig)


def run(cfg: Config, exposure: dict, validation: pd.DataFrame, calibration: pd.DataFrame, sensitivity: pd.DataFrame,
        checks: pd.DataFrame, kinds: pd.DataFrame, out: Path = Path("docs/results")) -> None:
    out.mkdir(parents=True, exist_ok=True)
    s = Scene(cfg)
    by_date = pd.read_parquet(cfg.path("out", "flood_by_date.parquet"))
    figure_radar(cfg, s, out)
    figure_agreement(cfg, s, out)
    figure_timeline(by_date, out)
    con = duckdb.connect()
    cells, fac = (str(cfg.path("out", f)) for f in ("h3_exposure.parquet", "facilities.parquet"))
    top = con.execute(f"""
        SELECT h3, round(either_flood_ha / land_ha * 100) AS flooded_pct, either_people AS people_in_water,
               either_cropland_ha AS cropland_ha
        FROM read_parquet('{cells}') ORDER BY either_people DESC LIMIT 5""").df()
    status = con.execute(f"""
        SELECT either_status AS status, count(*) AS facilities, count(*) FILTER (level = 'hospital') AS hospitals
        FROM read_parquet('{fac}') GROUP BY 1 ORDER BY 2 DESC""").df()
    near = con.execute(f"""
        SELECT name, level, least(radar_distance_m, optical_distance_m) AS metres_to_flood
        FROM read_parquet('{fac}') ORDER BY 3 LIMIT 3""").df()
    ext = pd.DataFrame([{"map": k, **v} for k, v in exposure["largest_extent"].items()])
    a, window = exposure["study_area"], cfg.raw["exposure"]["flood_window"]
    cols = ["radar", "optical", "days_apart", "zone", "clear_share", "radar_km2", "reference_km2", "precision",
            "recall", "f1", "iou"]
    text = f"""# Results of the last full run

Written by `garissa-flood report`. Do not edit by hand.

## Land under water at some point between {window[0]} and {window[1]}, all dates added together

{md(ext, {'flood_km2': 1, 'cropland_ha': 0, 'people': 0})}
The floodplain searched is {a['floodplain_km2']:,.0f} km2, with {a['cropland_ha']:,.0f} ha of mapped cropland and
{a['people_floodplain']:,.0f} people. Permanent water is not counted.

## Flood by date

{md(by_date, {'flood_km2': 1, 'cropland_ha': 0, 'people': 0})}
`clear_share` is the part of the floodplain the optical image could see.

## Health facilities on open maps

{md(status)}
Closest to the water:

{md(near, {'metres_to_flood': 0})}
"Near water" means within {cfg.raw['exposure']['facility_near_m']} m. Open maps hold {a['facilities']} facilities here.

## Five H3 cells with the most people in the water (either map)

{md(top, {'flooded_pct': 0, 'people_in_water': 0, 'cropland_ha': 0})}
## Radar against optical

{md(validation[cols], {'radar_km2': 1, 'reference_km2': 1})}
## Does the choice of optical threshold matter? (8 May radar, 14 May optical, south)

{md(sensitivity, {'mndwi_threshold': 1, 'reference_km2': 1})}
## What each part of the rule adds (8 May radar, 14 May optical)

{md(kinds, {'false_flood_2_april_km2': 1})}
## Rules tried in the north

{md(calibration, {'water_vv_db': 0, 'min_drop_db': 1, 'grow_drop_db': 1, 'f1_north': 3})}
## Quality checks

{md(checks)}"""
    (out / "summary.md").write_text(text)
    validation.to_csv(out / "validation.csv", index=False, float_format="%.4f")
    calibration.to_csv(out / "calibration.csv", index=False, float_format="%.4f")
    (out / "summary.json").write_text(json.dumps(exposure, indent=2) + "\n")
