"""Measures live Gemini field-level extraction accuracy on all 10 dev synthetic claims."""

import json
from pathlib import Path
from tabulate import tabulate

from app.extraction.extractor import extract_claim

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEV_DIR = BACKEND_DIR / "data" / "raw" / "synthetic_claims" / "dev"
EVAL_DIR = BACKEND_DIR / "data" / "raw" / "eval"

FIELDS = [
    "patient_name",
    "policy_number",
    "admission_date",
    "discharge_date",
    "diagnosis",
    "total_billed",
    "line_item_count",
]


def main() -> None:
    counts = {f: [0, 0] for f in FIELDS}  # [correct, total]

    for claim_folder in sorted(DEV_DIR.iterdir()):
        if not claim_folder.is_dir():
            continue
        code = claim_folder.name
        label = json.loads((EVAL_DIR / f"{code}.json").read_text(encoding="utf-8"))

        doc_paths = {
            "hospital_bill": claim_folder / "hospital_bill.pdf",
            "discharge_summary": claim_folder / "discharge_summary.pdf",
            "id_proof": claim_folder / "id_proof.pdf",
        }
        extracted = extract_claim(doc_paths)

        checks = {
            "patient_name": (extracted.patient_name or "").strip().lower() == label["patient_name"].strip().lower(),
            "policy_number": (extracted.policy_number or "").strip().lower() == label["policy_number"].strip().lower(),
            "admission_date": (extracted.admission_date.isoformat() if extracted.admission_date else None) == label["admission_date"],
            "discharge_date": (extracted.discharge_date.isoformat() if extracted.discharge_date else None) == label["discharge_date"],
            "diagnosis": (
                True
                if not label["include_discharge_summary"] and extracted.diagnosis is None
                else label["diagnosis"].lower() in (extracted.diagnosis or "").lower()
            ),
            "total_billed": extracted.total_billed is not None and abs(extracted.total_billed - label["declared_total_billed"]) < 0.01,
            "line_item_count": len(extracted.line_items) == len(label["line_items"]),
        }

        for field, ok in checks.items():
            counts[field][1] += 1
            if ok:
                counts[field][0] += 1

        misses = [f for f, ok in checks.items() if not ok]
        print(f"{code}: confidence={extracted.extraction_confidence} conflicts={len(extracted.conflicts)} misses={misses}")

    rows = []
    total_ok = 0
    total_all = 0
    for field, (ok, tot) in counts.items():
        total_ok += ok
        total_all += tot
        rows.append([field, ok, tot, f"{(ok / tot) * 100:.1f}%"])

    overall = (total_ok / total_all) * 100
    rows.append(["OVERALL", total_ok, total_all, f"{overall:.1f}%"])
    print("\n" + tabulate(rows, headers=["Field", "Correct", "Total", "Accuracy"], tablefmt="github"))

    if overall < 90.0:
        raise SystemExit(f"Extraction accuracy {overall:.1f}% is below 90% target")


if __name__ == "__main__":
    main()
