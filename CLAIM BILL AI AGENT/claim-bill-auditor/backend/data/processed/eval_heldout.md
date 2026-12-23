# ClaimPilot Synthetic Evaluation (heldout split)

- **Claims evaluated:** 6 (synthetic data)
- **Decision Accuracy:** 100.0%
- **Expected Clause Hit Rate:** 83.3%
- **Payout Mean Absolute Error (MAE):** INR 0.00
- **Average Latency / Claim:** 29.47s

| claim_code   | scanned   | expected_decision   | predicted_decision   | decision_match   |   expected_payout |   predicted_payout |   payout_abs_error |   expected_clause |   cited_clauses | clause_hit   |   latency_sec | failure_bucket   |
|--------------|-----------|---------------------|----------------------|------------------|-------------------|--------------------|--------------------|-------------------|-----------------|--------------|---------------|------------------|
| CLM-HELD-001 | False     | approve             | approve              | True             |             72000 |              72000 |                  0 |               2.1 |             2.1 | True         |         28.46 | None             |
| CLM-HELD-002 | True      | partial_approve     | partial_approve      | True             |             24750 |              24750 |                  0 |               5.1 |             5.1 | True         |         45.82 | None             |
| CLM-HELD-003 | False     | reject              | reject               | True             |                 0 |                  0 |                  0 |               3.2 |             3.2 | True         |         38.47 | None             |
| CLM-HELD-004 | False     | needs_info          | needs_info           | True             |                 0 |                  0 |                  0 |               1.1 |             1.1 | True         |          4.74 | None             |
| CLM-HELD-005 | False     | partial_approve     | partial_approve      | True             |             19800 |              19800 |                  0 |               4.1 |             4.1 | True         |         30.37 | None             |
| CLM-HELD-006 | True      | approve             | approve              | True             |             18900 |              18900 |                  0 |               2.1 |             1.1 | False        |         28.97 | None             |
