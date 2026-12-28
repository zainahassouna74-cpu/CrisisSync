"""Train and evaluate the risk and category models.

Run: python -m ml.train        (needs requirements-dev.txt)
Reads  data/synthetic_reports.csv
Writes ml/model.json           weights used by the server
       ml/evaluation.json      measured results quoted in docs/testing.md

Reports are split by scenario, so reworded copies of one story are never in both train and test.
"""
import csv
import json
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, precision_recall_fscore_support
from sklearn.model_selection import GridSearchCV, GroupKFold, StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.svm import LinearSVC

from backend.services.classifier import find_danger, find_policy
from backend.services.text import features
from ml import baseline

ROOT = Path(__file__).resolve().parent.parent
LEVELS = ["Low", "Medium", "High"]
SEED = 20261226


def pipeline(classifier):
    return Pipeline([("tfidf", TfidfVectorizer(analyzer=features, min_df=2, sublinear_tf=True)), ("clf", classifier)])


def tuned(classifier, texts, labels, groups):
    """Choose C using grouped cross-validation inside the training data only."""
    search = GridSearchCV(pipeline(classifier), {"clf__C": [0.3, 1, 3, 10]}, scoring="f1_macro",
                          cv=GroupKFold(5), n_jobs=-1)
    return search.fit(texts, labels, groups=groups)


def report(truth, predicted, labels=LEVELS):
    p, r, f, n = precision_recall_fscore_support(truth, predicted, labels=labels, zero_division=0)
    return {"accuracy": round(accuracy_score(truth, predicted), 3), "macro_precision": round(p.mean(), 3),
            "macro_recall": round(r.mean(), 3), "macro_f1": round(f.mean(), 3),
            "per_class": {name: {"precision": round(p[i], 3), "recall": round(r[i], 3), "f1": round(f[i], 3),
                                 "reports": int(n[i])} for i, name in enumerate(labels)},
            "confusion_matrix_rows_truth": confusion_matrix(truth, predicted, labels=labels).tolist()}


def danger_report(truth, texts):
    found = np.array([bool(find_danger(text)[0]) for text in texts])
    tp, fp, fn = int((found & truth).sum()), int((found & ~truth).sum()), int((~found & truth).sum())
    return {"precision": round(tp / max(1, tp + fp), 3), "recall": round(tp / max(1, tp + fn), 3), "tp": tp, "fp": fp, "fn": fn}


def export(model):
    """Convert a scikit-learn pipeline into plain numbers the server can read."""
    tfidf, clf = model.named_steps["tfidf"], model.named_steps["clf"]
    return {"classes": clf.classes_.tolist(), "bias": clf.intercept_.round(4).tolist(),
            "weights": {term: [round(float(tfidf.idf_[i]), 3), *clf.coef_[:, i].round(3).tolist()]
                        for term, i in sorted(tfidf.vocabulary_.items())}}


def main():
    with (ROOT / "data" / "synthetic_reports.csv").open(encoding="utf-8-sig") as file:
        rows = list(csv.DictReader(file))
    texts = np.array([f"{r['incident_title']}. {r['incident_description']}" for r in rows])
    risk = np.array([r["risk_label"] for r in rows])
    category = np.array([r["category"] for r in rows])
    danger = np.array([r["immediate_danger"] == "1" for r in rows])
    groups = np.array([r["scenario_id"] for r in rows])

    logistic = LogisticRegression(max_iter=3000, class_weight="balanced", random_state=SEED)
    svm = LinearSVC(class_weight="balanced", random_state=SEED)

    # Every report is predicted once, by a model that never saw its scenario.
    out = {name: np.empty(len(rows), dtype=object) for name in ("logistic", "svm", "category")}
    for train, test in StratifiedGroupKFold(5, shuffle=True, random_state=SEED).split(texts, risk, groups):
        for name, clf, target in (("logistic", logistic, risk), ("svm", svm, risk), ("category", logistic, category)):
            out[name][test] = tuned(clf, texts[train], target[train], groups[train]).predict(texts[test])
    old = np.array([baseline.predict(text) for text in texts])
    rules = np.array([bool(find_danger(text)[0] or find_policy(text)) for text in texts])
    combined = np.where(rules, "High", out["logistic"])

    categories = sorted(set(category))
    evaluation = {
        "method": "5-fold cross-validation grouped by scenario; C chosen by inner grouped folds",
        "reports": len(rows), "scenarios": len(set(groups)),
        "old_keyword_rules": report(risk, old), "linear_svm": report(risk, out["svm"]),
        "logistic_regression": report(risk, out["logistic"]),
        "deployed_logistic_plus_safety_rules": report(risk, combined),
        "immediate_danger_rules": danger_report(danger, texts),
        "category_suggestion": {k: v for k, v in report(category, out["category"], categories).items()
                                if k in ("accuracy", "macro_f1")},
    }
    final_risk, final_category = tuned(logistic, texts, risk, groups), tuned(logistic, texts, category, groups)
    evaluation["chosen_C"] = {"risk": final_risk.best_params_["clf__C"], "category": final_category.best_params_["clf__C"]}
    (ROOT / "ml" / "model.json").write_text(json.dumps(
        {"risk": export(final_risk.best_estimator_), "category": export(final_category.best_estimator_)},
        ensure_ascii=False, separators=(",", ":")), "utf-8")
    (ROOT / "ml" / "evaluation.json").write_text(json.dumps(evaluation, ensure_ascii=False, indent=1), "utf-8")
    print(json.dumps(evaluation, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
