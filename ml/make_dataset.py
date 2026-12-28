"""Build data/synthetic_reports.csv from the hand-written scenarios.

Run: python -m ml.make_dataset
The fixed seed makes the output identical every time. No real people or places are used.
"""
import csv
import json
import random
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "data" / "synthetic_reports.csv"
SEED = 20261226
FIELDS = ["report_id", "synthetic_citizen_id", "synthetic_name", "synthetic_phone", "governorate", "camp_id",
          "neighborhood", "landmark", "incident_title", "incident_description", "category", "risk_label",
          "immediate_danger", "report_datetime", "ground_truth_incident_group", "scenario_id"]
FIRST = ["سامر", "ليان", "يزن", "رهف", "كرم", "جنى", "تيم", "سلمى", "آدم", "نور", "عمر", "هديل"]
LAST = ["التجريبي", "الافتراضي", "النموذجي", "المثالي"]
OPENERS = ["", "", "", "السلام عليكم، ", "لو سمحتم، ", "يعطيكم العافية، ", "للتبليغ: "]
CLOSERS = ["", "", "", ". نرجو المتابعة", ". شكرًا لكم", ". الرجاء إرسال المختصين", ". بنستنى ردكم"]
NEAR = ["", "", "قرب ", "بجانب ", "جنب ", "مقابل "]


def load_scenarios():
    for number, line in enumerate((line for line in (ROOT / "ml" / "scenarios.txt").read_text("utf-8").splitlines()
                                   if line and not line.startswith("#")), start=1):
        category, level, danger, title, formal, dialect = line.split("|")
        yield {"id": f"S{number:03d}", "category": category, "level": level, "danger": int(danger),
               "title": title, "texts": [formal, dialect]}


def casual_spelling(rng, text):
    """Spelling habits that are common on phones."""
    for old, new in rng.sample([("ة ", "ه "), ("أ", "ا"), ("إ", "ا"), ("ى ", "ي "), ("،", "")], 2):
        text = text.replace(old, new)
    return text


def citizen(number):
    return {"synthetic_citizen_id": f"DEMO-ID-{number:06d}", "synthetic_phone": f"0500{number:06d}",
            "synthetic_name": f"{FIRST[number % len(FIRST)]} {LAST[number // len(FIRST) % len(LAST)]}"}


def build():
    rng = random.Random(SEED)
    camps = json.loads((ROOT / "data" / "places.json").read_text("utf-8"))
    rows, next_citizen, next_group = [], 1, 1
    scenarios = list(load_scenarios())
    # Every scenario happens once; a third of them happen again elsewhere as an independent incident.
    for scenario in scenarios + rng.sample(scenarios, 45):
        camp = rng.choice(camps)
        neighborhood = rng.choice(list(camp["places"]))
        landmark = rng.choice(camp["places"][neighborhood])
        start = datetime(2026, 11, 1, 6) + timedelta(minutes=rng.randrange(40 * 24 * 60))
        people = []
        for index in range(rng.choice([1, 1, 2, 2, 3, 3, 4, 5, 6])):
            if people and rng.random() < 0.12:
                person = rng.choice(people)          # the same citizen reports again
            else:
                person = citizen(next_citizen)
                people.append(person)
                next_citizen += 1
            text = scenario["texts"][index % 2]
            title = scenario["title"] if rng.random() < 0.6 else " ".join(text.split()[:5]).strip("،")
            if rng.random() < 0.35:
                text += f" {rng.choice(['قرب', 'جنب', 'عند'])} {landmark}"
            text = rng.choice(OPENERS) + text + rng.choice(CLOSERS)
            if rng.random() < 0.4:
                text = casual_spelling(rng, text)
            rows.append({"report_id": 0, **person, "governorate": camp["governorate"], "camp_id": camp["code"],
                         "neighborhood": neighborhood, "landmark": rng.choice(NEAR) + landmark,
                         "incident_title": title, "incident_description": text, "category": scenario["category"],
                         "risk_label": scenario["level"], "immediate_danger": scenario["danger"],
                         "report_datetime": (start + timedelta(minutes=rng.randrange(36 * 60) if index else 0)).isoformat(),
                         "ground_truth_incident_group": f"G{next_group:03d}", "scenario_id": scenario["id"]})
        next_group += 1
    rows.sort(key=lambda row: (row["report_datetime"], row["synthetic_citizen_id"]))
    for number, row in enumerate(rows, start=1):
        row["report_id"] = f"SYN-{number:04d}"
    return rows


def main():
    rows = build()
    with OUTPUT.open("w", encoding="utf-8-sig", newline="") as file:   # utf-8-sig opens correctly in Excel
        writer = csv.DictWriter(file, FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} reports, {len({r['ground_truth_incident_group'] for r in rows})} incidents -> {OUTPUT.name}")


if __name__ == "__main__":
    main()
