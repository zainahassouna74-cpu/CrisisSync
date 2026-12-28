"""Measure how well reports are grouped into incidents, and check the text threshold.

Run: python -m ml.evaluate_clustering     Writes ml/clustering_evaluation.json
Half of the scenarios are used to look at thresholds, the other half only for the final result.
"""
import csv
import json
from datetime import datetime
from itertools import combinations
from types import SimpleNamespace

from backend.services.clustering import TEXT_MATCH, compare, is_match
from ml.train import ROOT


def score(pairs, threshold):
    tp = sum(m and same for m, same in ((is_match(r, threshold), same) for r, same in pairs))
    predicted, actual = sum(is_match(r, threshold) for r, _ in pairs), sum(same for _, same in pairs)
    p, r = tp / max(1, predicted), tp / max(1, actual)
    return {"precision": round(p, 3), "recall": round(r, 3), "f1": round(2 * p * r / max(1e-9, p + r), 3),
            "wrong_merges": predicted - tp, "missed": actual - tp}


def hard_cases():
    """Different incidents of one category at one place: the case where the old rules always merged."""
    with (ROOT / "data" / "synthetic_reports.csv").open(encoding="utf-8-sig") as file:
        rows = list(csv.DictReader(file))
    make = lambda row, **changes: SimpleNamespace(**{**dict(
        title=row["incident_title"], description=row["incident_description"], neighborhood=row["neighborhood"],
        landmark=row["landmark"], occurred_at=datetime.fromisoformat(row["report_datetime"]),
        group=row["ground_truth_incident_group"], scenario=row["scenario_id"], category=row["category"],
        camp=row["camp_id"]), **changes})
    real = [make(row) for row in rows]
    same_place = [make(row, neighborhood="حي الاختبار", landmark="ساحة الاختبار", camp="TEST",
                       occurred_at=datetime(2026, 11, 1)) for row in rows]
    return real, same_place


def main():
    real, same_place = hard_cases()
    def pairs(items, half):
        chosen = [i for i in items if int(i.scenario[1:]) % 2 == half]
        return [(compare(a, b), a.group == b.group) for a, b in combinations(chosen, 2)
                if a.camp == b.camp and a.category == b.category and (a.group == b.group or a.scenario != b.scenario or a.camp != "TEST")]
    result = {"threshold_used": TEXT_MATCH, "threshold_search_hard_half_A": {}}
    for threshold in (0.01, 0.04, 0.06, 0.08, 0.10, 0.12, 0.15, 0.20):
        result["threshold_search_hard_half_A"][str(threshold)] = score(pairs(same_place, 1), threshold)
    result["hard_half_B_same_place_same_time"] = {"old_threshold_0.01": score(pairs(same_place, 0), 0.01),
                                                  "chosen": score(pairs(same_place, 0), TEXT_MATCH)}
    result["normal_half_B"] = score(pairs(real, 0), TEXT_MATCH)
    (ROOT / "ml" / "clustering_evaluation.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), "utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
