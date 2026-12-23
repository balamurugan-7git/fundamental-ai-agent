# AI Agent Projects — Balamurugan P

## Featured Project: [ClaimPilot (`claim-bill-auditor`)](./CLAIM%20BILL%20AI%20AGENT/claim-bill-auditor)

**ClaimPilot** is a live, neuro-symbolic, Human-in-the-Loop (HITL) AI agent that audits medical insurance claim bundles (**hospital bill PDF + discharge summary PDF + ID proof**) against insurance policy PDFs.

* **Live Demo (Vercel):** https://frontend-seven-mu-99dhq45nwi.vercel.app
* **Live API (Render):** https://claimpilot-backend-r4ca.onrender.com/docs
* **Portfolio:** https://balamurugan-portfolio-nu.vercel.app

### Key Engineering Highlights
- **Neuro-Symbolic Separation:** Gemini handles unstructured extraction, shorthand normalization, and policy reasoning; deterministic Python computes every total, duplicate charge, consumable deduction, room-rent sub-limit proportion, and final payout (**zero LLM arithmetic**).
- **Layout-Aware Parsing & OCR Fallback:** Uses `PyMuPDF4LLM` to preserve multi-column hospital bill tables, falling back to Tesseract / Gemini Vision OCR on scanned image pages, wrapped in `<untrusted_document>` prompt-injection tags.
- **Wrong-File & Swapped-Slot Guardrail:** Detects unrelated uploads or swapped Hospital Bill / Discharge Summary slots before LLM reasoning.
- **Clause-Level Hybrid Policy RAG:** Splits policies on numbered clause boundaries (`1.1`, `3.2`, `4.1`) and retrieves via **Chroma + BM25** Reciprocal Rank Fusion.
- **LangGraph Verification Loop & HITL:** `check_citations_node` verifies cited `clause_id`s, verbatim quotes, and rule consistency, and the React Reviewer Workbench streams source document pages as inline PNG images alongside JWT-protected Approve/Override controls.
- **Observed Verification:** `25/25` `pytest` tests passing; Policy Retrieval Hit@3 `100.0%` (`15/15`); Held-out Evaluation (`6` unseen claims including `2` scanned PDFs): **100.0% Decision Accuracy**, **INR 0.00 Payout MAE**, **83.3% Clause Hit Rate**.

---

### Repository Contents
- [`CLAIM BILL AI AGENT/claim-bill-auditor`](./CLAIM%20BILL%20AI%20AGENT/claim-bill-auditor) — Full ClaimPilot backend (FastAPI + LangGraph), React/Vite Reviewer Workbench, Dockerfile, and evaluation scripts.
- [`main.py`](./main.py) & [`tools.py`](./tools.py) — Fundamental LangChain/LangGraph single-agent tool-calling starter.
