"""Runs end-to-end ClaimPilot evaluation on synthetic heldout (or dev) claims and exports CSV/Markdown reports."""

from __future__ import annotations

import argparse
import csv
import json
import time
from pathlib import Path
from tabulate import tabulate

from app.agent.graph import claim_review_graph

BACKEND_DIR = Path(__file__).resolve().parent.parent
CLAIMS_ROOT = BACKEND_DIR / "data" / "raw" / "synthetic_claims"
EVAL_DIR = BACKEND_DIR / "data" / "raw" / "eval"
PROCESSED_DIR = BACKEND_DIR / "data" / "processed"


def _categorize_failure(label: dict, state: dict) -> str:
    """Assign a clean root-cause bucket whenever a claim misses decision or payout."""
    review = state["final_review"]
    claim_data = state.get("claim_data")
    retrieved = {c.clause_id for c in state.get("retrieved_clauses", [])}

    if claim_data is None or claim_data.extraction_confidence < 0.5:
        return "Extraction/OCR"
    if label["expected_clause"] not in retrieved and label["expected_decision"] != "needs_info":
        return "Retrieval"
    if review.payout and abs(review.payout.approved_payout - label["expected_approved_payout"]) > 1.0:
        return "Rule/Normalization"
    if review.decision != label["expected_decision"]:
        return "Reasoning/Citation"
    return "None"


def evaluate_split(split: str) -> list[dict]:
    """Run claim_review_graph over every claim in the requested split ('heldout' or 'dev')."""
    split_dir = CLAIMS_ROOT / split
    rows: list[dict] = []

    for claim_folder in sorted(split_dir.iterdir()):
        if not claim_folder.is_dir():
            continue
        code = claim_folder.name
        label = json.loads((EVAL_DIR / f"{code}.json").read_text(encoding="utf-8"))

        file_paths = {}
        for doc_name in ("hospital_bill", "discharge_summary", "id_proof"):
            p = claim_folder / f"{doc_name}.pdf"
            if p.exists():
                file_paths[doc_name] = str(p)

        t0 = time.perf_counter()
        state = claim_review_graph.invoke(
            {
                "claim_code": code,
                "policy_id": label["policy_id"],
                "file_paths": file_paths,
                "retry_count": 0,
                "trace_steps": [],
            }
        )
        elapsed = round(time.perf_counter() - t0, 2)

        review = state["final_review"]
        pred_payout = review.payout.approved_payout if review.payout else 0.0
        exp_payout = float(label["expected_approved_payout"])
        cited_ids = [r.clause_id for r in review.reasons]

        decision_ok = review.decision == label["expected_decision"]
        payout_err = round(abs(pred_payout - exp_payout), 2)
        clause_hit = label["expected_clause"] in cited_ids
        failure_bucket = "None" if (decision_ok and payout_err <= 1.0) else _categorize_failure(label, state)

        rows.append(
            {
                "claim_code": code,
                "scanned": label["scanned_bill"],
                "expected_decision": label["expected_decision"],
                "predicted_decision": review.decision,
                "decision_match": decision_ok,
                "expected_payout": exp_payout,
                "predicted_payout": pred_payout,
                "payout_abs_error": payout_err,
                "expected_clause": label["expected_clause"],
                "cited_clauses": ",".join(cited_ids),
                "clause_hit": clause_hit,
                "latency_sec": elapsed,
                "failure_bucket": failure_bucket,
            }
        )
        print(
            f"{code} (scanned={label['scanned_bill']}): "
            f"decision={review.decision}/{label['expected_decision']} | "
            f"payout={pred_payout}/{exp_payout} | clauses={cited_ids} | {elapsed}s"
        )

    return rows


def save_reports(rows: list[dict], split: str) -> None:
    """Write CSV and Markdown summary tables to data/processed/."""
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = PROCESSED_DIR / f"eval_{split}.csv"
    md_path = PROCESSED_DIR / f"eval_{split}.md"

    if rows:
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)

    total = len(rows)
    dec_acc = (sum(1 for r in rows if r["decision_match"]) / total * 100) if total else 0.0
    clause_acc = (sum(1 for r in rows if r["clause_hit"]) / total * 100) if total else 0.0
    mae = (sum(r["payout_abs_error"] for r in rows) / total) if total else 0.0
    avg_lat = (sum(r["latency_sec"] for r in rows) / total) if total else 0.0

    table_md = tabulate(rows, headers="keys", tablefmt="github")
    summary_md = (
        f"# ClaimPilot Synthetic Evaluation ({split} split)\n\n"
        f"- **Claims evaluated:** {total} (synthetic data)\n"
        f"- **Decision Accuracy:** {dec_acc:.1f}%\n"
        f"- **Expected Clause Hit Rate:** {clause_acc:.1f}%\n"
        f"- **Payout Mean Absolute Error (MAE):** INR {mae:.2f}\n"
        f"- **Average Latency / Claim:** {avg_lat:.2f}s\n\n"
        f"{table_md}\n"
    )
    md_path.write_text(summary_md, encoding="utf-8")
    print(f"\nSaved {csv_path} and {md_path}")
    print(f"SUMMARY -> Decision Accuracy: {dec_acc:.1f}% | Clause Hit: {clause_acc:.1f}% | Payout MAE: INR {mae:.2f} | Avg Latency: {avg_lat:.2f}s")


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate ClaimPilot on synthetic claims.")
    parser.add_argument("--split", choices=["heldout", "dev"], default="heldout")
    args = parser.parse_args()
    rows = evaluate_split(args.split)
    save_reports(rows, args.split)


if __name__ == "__main__":
    main()
