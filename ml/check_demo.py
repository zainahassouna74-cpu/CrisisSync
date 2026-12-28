"""Independent check: run the finished model on the demo incidents, which were never used in training.

Run: python -m ml.check_demo      Adds "demo_incidents_check" to ml/evaluation.json.
"""
import json
from pathlib import Path

from backend.services.classifier import assess, suggest_category
from ml.train import LEVELS, ROOT, report
from ml import baseline


def main():
    lines = [line.split("|") for line in (ROOT / "data" / "demo_incidents.txt").read_text("utf-8").splitlines()
             if line and not line.startswith("#")]
    cases = [(row[0], row[1], row[2] == "1", row[5], text) for row in lines for text in row[6:8]]
    results = [assess(title, text) for _, _, _, title, text in cases]
    truth, levels = [case[1] for case in cases], [r["level"] for r in results]
    found, danger = [r["immediate_danger"] for r in results], [case[2] for case in cases]
    wrong = [r["needs_review"] for r, t in zip(results, truth) if r["level"] != t]
    summary = {
        "texts": len(cases), "deployed": report(truth, levels),
        "old_keyword_rules": report(truth, [baseline.predict(f"{c[3]}. {c[4]}") for c in cases]),
        "immediate_danger": {"tp": sum(f and d for f, d in zip(found, danger)), "fp": sum(f and not d for f, d in zip(found, danger)),
                             "fn": sum(d and not f for f, d in zip(found, danger))},
        "category_accuracy": round(sum(suggest_category(c[3], c[4])[0] == c[0] for c in cases) / len(cases), 3),
        "wrong_predictions": len(wrong), "wrong_and_flagged_for_review": sum(wrong),
        "correct_but_flagged": sum(r["needs_review"] for r, t in zip(results, truth) if r["level"] == t)}
    path = Path(ROOT / "ml" / "evaluation.json")
    path.write_text(json.dumps({**json.loads(path.read_text("utf-8")), "demo_incidents_check": summary}, ensure_ascii=False, indent=1), "utf-8")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
