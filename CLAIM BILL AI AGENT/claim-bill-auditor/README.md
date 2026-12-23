# ClaimPilot (`claim-bill-auditor`) — AI Insurance Claim Review Agent

ClaimPilot is a neuro-symbolic, Human-in-the-Loop (HITL) AI agent that reviews medical insurance claim bundles (**hospital bill PDF + discharge summary PDF + ID proof**) against an insurance policy PDF and produces a verified, evidence-backed review recommendation (`approve`, `partial_approve`, `reject`, or `needs_info`) with exact Python-computed payouts.

> **Data Notice:** All insurance policies in `backend/data/raw/policies/` and all claim documents in `backend/data/raw/synthetic_claims/` are synthetic test data. No real patient data is used.

---

## Architecture

1. **Extract (`PyMuPDF4LLM` + OCR Fallback):** Extracts itemized tables from digital PDFs and automatically triggers OCR (`pytesseract` when installed, or Gemini Vision fallback) on scanned image pages (`< 50` text chars). Text is wrapped in `<untrusted_document>` tags and parsed into **nullable** Pydantic schemas (`ClaimData`).
2. **Normalize & Validate (100% Python Math):** Maps hospital shorthand (`Lap. Cholecystectomy`, `Sterile Gloves`) to standardized policy categories and runs 6 deterministic checks (required docs, date logic, identity match, waiting periods & exclusions, arithmetic/duplicates, and non-payable consumables / proportional room-rent caps). **The LLM never computes payouts.**
3. **Hybrid Policy RAG (`Chroma` + `BM25`):** Policies are split on numbered clause boundaries (`1.1`, `3.2`, `4.1`) and searched using Gemini API embeddings (`gemini-embedding-001`) + `rank-bm25` merged via Reciprocal Rank Fusion.
4. **LangGraph Decision & Citation Verification:** Combines rules, Python payout math, and retrieved clauses, then verifies in `check_citations_node` that every cited `clause_id` exists, every quote matches retrieved text verbatim, and the decision never contradicts Python rules (retrying up to 2 times or escalating to `needs_info`).
5. **Reviewer Workbench (`React + Vite`):** Side-by-side source PDF viewer, Python rule breakdown, itemized deductions, clickable policy citations, and JWT-protected Approve / Override controls with audit logging.

---

## Observed Synthetic Evaluation Results

### Phase 2 — Policy Retrieval (`CareShield_Silver_Policy.pdf`, 15 questions)
- **Top-3 Clause Hit Rate:** `15 / 15` (**100.0%**)

### Phase 3 — Field Extraction (`10 dev` claims, 70 fields)
- **Per-Field Accuracy:** `70 / 70` (**100.0%**) across `patient_name`, `policy_number`, `admission_date`, `discharge_date`, `diagnosis`, `total_billed`, and `line_item_count`.

### Phase 7 — Untouched Held-Out Evaluation (`6 heldout` claims on `MediGuard_Gold_Policy.pdf`, including 2 scanned PDFs)
- **Decision Accuracy:** **100.0%** (6/6)
- **Payout Mean Absolute Error (MAE):** **INR 0.00**
- **Expected Clause Hit Rate:** Improved from **66.7%** (4/6) -> **83.3%** (5/6) after tightening approval citation rules
- **Average Latency / Claim:** **29.47s**

---

## Local Setup

### 1. Backend (FastAPI)
```powershell
cd backend
.\.venv\Scripts\activate
pip install -r requirements.txt
# Set GOOGLE_API_KEY in .env (copy from ../.env.example)
python -m scripts.generate_claims
python -m scripts.verify_phase2_rag
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend (React + Vite)
```powershell
cd frontend
npm install
npm run dev
```

### 3. Tests & Evaluation
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m scripts.run_eval --split heldout
```
