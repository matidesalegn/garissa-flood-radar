"""Typed access to config/pipeline.yaml."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import yaml

from garissa_flood.grid import Grid


@dataclass(frozen=True)
class Config:
    raw: dict
    data_dir: Path

    @property
    def grid(self) -> Grid:
        a = self.raw["area"]
        return Grid.from_bbox(a["bbox"], a["resolution"])

    @property
    def radar_dates(self) -> list[str]:
        r = self.raw["radar"]
        return sorted([*r["baseline_dates"], *r["event_dates"]])

    def path(self, *parts: str) -> Path:
        p = self.data_dir.joinpath(*parts)
        p.parent.mkdir(parents=True, exist_ok=True)
        return p


def validate(raw: dict) -> None:
    r = raw["radar"]
    both = set(r["baseline_dates"]) & set(r["event_dates"])
    if both:
        raise ValueError(f"dates cannot be both baseline and event: {sorted(both)}")
    if max(r["baseline_dates"]) >= min(r["event_dates"]):
        raise ValueError("the dry baseline must end before the first event date")
    w, s, e, n = raw["area"]["bbox"]
    if not (w < e and s < n):
        raise ValueError(f"bbox must be west, south, east, north: {raw['area']['bbox']}")


def load(path: str | Path = "config/pipeline.yaml", data_dir: str | Path | None = None) -> Config:
    raw = yaml.safe_load(Path(path).read_text())
    validate(raw)
    return Config(raw, Path(data_dir or os.environ.get("DATA_DIR", "data")))
