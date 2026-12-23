"""Command line: each step can run alone, `all` runs them in order."""
from __future__ import annotations

import argparse
import json
import logging
import time
import warnings
from pathlib import Path

import pandas as pd

from garissa_flood import catalog, config, evaluate, export, exposure, ingest, maps, quality, remote, report

log = logging.getLogger("garissa_flood")
CATALOG = Path("catalog")
STEPS = ("ingest", "maps", "exposure", "export", "validate", "checks", "report")


def do_ingest(cfg: config.Config) -> None:
    items = catalog.load_items(CATALOG)
    changed = catalog.verify(items)
    if changed:
        raise SystemExit("source files differ from the committed catalogue:\n" + "\n".join(changed))
    ingest.static(cfg)
    ingest.radar(cfg, items)
    ingest.optical(cfg, items)


def do_maps(cfg: config.Config) -> None:
    maps.features(cfg)
    maps.flood_maps(cfg)


def do_exposure(cfg: config.Config) -> None:
    cfg.path("out", "exposure.json").write_text(json.dumps(exposure.run(cfg), indent=2))


def do_validate(cfg: config.Config) -> None:
    s = maps.Scene(cfg)
    evaluate.against_optical(cfg, s).to_parquet(cfg.path("out", "validation.parquet"))
    evaluate.rule_kinds(cfg, s).to_parquet(cfg.path("out", "rule_kinds.parquet"))
    evaluate.reference_sensitivity(cfg, s).to_parquet(cfg.path("out", "sensitivity.parquet"))


def do_calibrate(cfg: config.Config) -> None:
    table = evaluate.calibrate(cfg)
    table.to_parquet(cfg.path("out", "calibration.parquet"))
    best = evaluate.best_rule(table)
    used = {k: cfg.raw["detection"][k] for k in best}
    print(table.round(3).to_string(index=False))
    if any(float(best[k]) != float(used[k]) for k in best):
        raise SystemExit(f"config/pipeline.yaml uses {used}, the best rule is {best}")
    log.info("the configured rule is the best one: %s", best)


def do_checks(cfg: config.Config) -> None:
    table = quality.run(cfg)
    table.to_parquet(cfg.path("out", "checks.parquet"))
    log.info("%d of %d checks pass", int(table.ok.sum()), len(table))
    quality.enforce(table)


def do_report(cfg: config.Config) -> None:
    def read(name: str) -> pd.DataFrame:
        return pd.read_parquet(cfg.path("out", f"{name}.parquet"))
    if not cfg.path("out", "calibration.parquet").exists():
        do_calibrate(cfg)
    report.run(cfg, json.loads(cfg.path("out", "exposure.json").read_text()), read("validation"),
               read("calibration"), read("sensitivity"), read("checks"), read("rule_kinds"))


def do_unosat(cfg: config.Config) -> None:
    table = evaluate.against_unosat(cfg, export.MAPS)
    Path("docs/results").mkdir(parents=True, exist_ok=True)
    table.to_csv("docs/results/unosat.csv", index=False, float_format="%.4f")
    print(report.md(table))


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="garissa-flood", description=__doc__)
    p.add_argument("step", choices=[*STEPS, "all", "catalog", "verify", "calibrate", "fetch-unosat", "unosat"])
    p.add_argument("--config", default="config/pipeline.yaml")
    p.add_argument("--data-dir")
    a = p.parse_args(argv)
    logging.basicConfig(level="INFO", format="%(asctime)s %(message)s")
    warnings.filterwarnings("ignore", message="Consolidated metadata")
    cfg = config.load(a.config, a.data_dir)
    single = {"ingest": do_ingest, "maps": do_maps, "exposure": do_exposure, "export": export.run,
              "validate": do_validate, "checks": do_checks, "report": do_report, "calibrate": do_calibrate,
              "unosat": do_unosat, "fetch-unosat": evaluate.fetch_unosat}
    if a.step == "catalog":
        catalog.build(cfg, CATALOG)
    elif a.step == "verify":
        changed = catalog.verify(catalog.load_items(CATALOG))
        print("\n".join(changed) or "every source file matches the catalogue")
        raise SystemExit(bool(changed))
    else:
        for step in STEPS if a.step == "all" else (a.step,):
            t = time.time()
            try:
                single[step](cfg)
            except remote.DownloadError as e:
                raise SystemExit(f"garissa-flood {step}: {e}") from None
            log.info("%s done in %.0f s", step, time.time() - t)
