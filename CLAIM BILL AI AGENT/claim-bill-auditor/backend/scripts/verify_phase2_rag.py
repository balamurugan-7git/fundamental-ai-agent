"""Ingests the sample policy PDFs into Chroma/SQLite and measures Top-3 Hit Rate on 15 questions."""

from pathlib import Path
from app.db import SessionLocal, init_db
from app.rag.ingest import ingest_policy
from app.rag.retriever import search

BACKEND_DIR = Path(__file__).resolve().parent.parent
POLICIES_DIR = BACKEND_DIR / "data" / "raw" / "policies"

TEST_QUESTIONS = [
    ("What counts as hospitalization hours requirement?", "1.1"),
    ("Are surgeon fees and diagnostic tests covered?", "2.1"),
    ("What is the maximum sum insured coverage?", "2.1"),
    ("Is illness within 30 days of policy start covered?", "3.1"),
    ("Are accidental injuries covered during initial waiting period?", "3.1"),
    ("How long is the waiting period for cataract surgery?", "3.2"),
    ("Is hernia or gallbladder stone covered in year one?", "3.2"),
    ("What is the daily room rent cap?", "4.1"),
    ("What happens if I choose a deluxe room above limit?", "4.1"),
    ("How many days after discharge must documents be submitted?", "4.2"),
    ("Which documents are mandatory to submit a claim?", "4.2"),
    ("Are sterile gloves and syringes covered?", "5.1"),
    ("Is hospital admission kit or registration fee payable?", "5.1"),
    ("Is cosmetic rhinoplasty covered?", "5.2"),
    ("Are plastic surgery procedures excluded unless trauma?", "5.2"),
]


def main() -> None:
    init_db()
    with SessionLocal() as db:
        res1 = ingest_policy(
            POLICIES_DIR / "CareShield_Silver_Policy.pdf",
            policy_id="POL-CARESHIELD-2026",
            policy_name="CareShield Silver Health Policy",
            db=db,
            bootstrap_yaml=True,
        )
        res2 = ingest_policy(
            POLICIES_DIR / "MediGuard_Gold_Policy.pdf",
            policy_id="POL-MEDIGUARD-2026",
            policy_name="MediGuard Gold Health Plan",
            db=db,
            bootstrap_yaml=True,
        )
        print("Ingested:", res1)
        print("Ingested:", res2)

    hits_at_3 = 0
    for question, expected_clause in TEST_QUESTIONS:
        results = search(question, policy_id="POL-CARESHIELD-2026", k=3)
        got_ids = [c.clause_id for c in results]
        matched = expected_clause in got_ids
        if matched:
            hits_at_3 += 1
        print(f"[{'HIT' if matched else 'MISS'}] expected={expected_clause} got={got_ids} | {question}")

    hit_rate = (hits_at_3 / len(TEST_QUESTIONS)) * 100
    print(f"\nPhase 2 Hit@3: {hits_at_3}/{len(TEST_QUESTIONS)} ({hit_rate:.1f}%)")
    if hit_rate < 85.0:
        raise SystemExit("Hit@3 below 85% target")


if __name__ == "__main__":
    main()
