"""What the pages say about the rule and the saved results."""
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG = yaml.safe_load((ROOT / "config/pipeline.yaml").read_text())


def test_a_chosen_value_at_the_edge_of_the_search_is_admitted():
    """At the edge of the range the best value may lie outside it, so the page has to say so."""
    text = (ROOT / "docs/decisions.md").read_text()
    for name, tried in CONFIG["calibration"]["grid"].items():
        if CONFIG["detection"][name] in (min(tried), max(tried)):
            assert f"`{name}` at {CONFIG['detection'][name]}" in text, f"{name} sits at the edge of {tried}"


def test_the_configured_rule_is_the_best_allowed_one_in_the_saved_search():
    best = pd.read_csv(ROOT / "docs/results/calibration.csv").query("allowed").iloc[0]
    assert all(best[name] == CONFIG["detection"][name] for name in CONFIG["calibration"]["grid"])
