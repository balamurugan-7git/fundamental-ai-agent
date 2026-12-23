"""Generates synthetic public-style insurance policy PDFs and labeled dev/heldout claim PDFs.

Uses PyMuPDF (already installed in .venv) so no extra PDF generation library is needed.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
import pymupdf

BACKEND_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = BACKEND_DIR / "data" / "raw"
POLICIES_DIR = RAW_DIR / "policies"
CLAIMS_DIR = RAW_DIR / "synthetic_claims"
EVAL_DIR = RAW_DIR / "eval"


@dataclass
class BillItemSpec:
    line_id: int
    description: str
    service_date: str
    quantity: float
    unit_price: float
    billed_amount: float


@dataclass
class ClaimScenario:
    claim_code: str
    split: str  # "dev" or "heldout"
    policy_id: str
    policy_start_date: str
    patient_name: str
    id_patient_name: str
    policy_number: str
    hospital_name: str
    diagnosis: str
    procedure: str | None
    admission_date: str
    discharge_date: str
    claim_submitted_date: str
    room_category: str
    room_rent_per_day: float
    days_admitted: int
    declared_total_billed: float
    line_items: list[BillItemSpec]
    include_discharge_summary: bool
    scanned_bill: bool
    expected_decision: str
    expected_clause: str
    expected_issues: list[str]
    expected_approved_payout: float


def _render_html_to_pdf(output_path: Path, html: str, scanned: bool = False) -> None:
    """Render styled HTML content to a PDF, optionally rasterizing pages as scanned images."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    mediabox = pymupdf.paper_rect("a4")
    where = mediabox + (36, 36, -36, -36)
    page = doc.new_page(width=mediabox.width, height=mediabox.height)
    page.insert_htmlbox(where, html)

    if not scanned:
        doc.save(output_path)
        doc.close()
        return

    # Rasterize every page to PNG bytes and rebuild an image-only PDF to simulate a scan.
    scan_doc = pymupdf.open()
    for p in doc:
        pix = p.get_pixmap(dpi=150)
        img_page = scan_doc.new_page(width=p.rect.width, height=p.rect.height)
        img_page.insert_image(img_page.rect, stream=pix.tobytes("png"))
    doc.close()
    scan_doc.save(output_path)
    scan_doc.close()


def generate_policies() -> None:
    """Create two synthetic public-style insurance policy wording PDFs."""
    care_shield_html = """
    <style>
      body { font-family: sans-serif; font-size: 10.5pt; line-height: 1.45; color: #111827; }
      h1 { font-size: 16pt; color: #1e3a8a; border-bottom: 1px solid #cbd5e1; padding-bottom: 6px; }
      h2 { font-size: 12pt; color: #0f172a; margin-top: 14px; }
      p { margin: 6px 0; }
    </style>
    <h1>CareShield Silver Health Insurance Policy — Policy Wording (POL-CARESHIELD-2026)</h1>
    <p><strong>Sum Insured:</strong> INR 500,000 | <strong>Co-payment:</strong> 0% | <strong>Filing Window:</strong> 30 days from discharge.</p>

    <h2>1.1 Definitions</h2>
    <p>1.1 Hospitalization means medically necessary inpatient admission for at least 24 consecutive hours in a registered hospital due to illness or accidental injury.</p>

    <h2>2.1 Inpatient Coverage</h2>
    <p>2.1 The Insurer will indemnify medically necessary inpatient hospital expenses including surgeon fees, diagnostic tests, room charges, and prescribed medicines up to the Sum Insured of INR 500,000.</p>

    <h2>3.1 Initial Waiting Period</h2>
    <p>3.1 Expenses related to the treatment of any illness contracted within 30 days from the policy start date are excluded, except claims arising directly from an accidental injury.</p>

    <h2>3.2 Specific Disease Waiting Period</h2>
    <p>3.2 A waiting period of 24 months (730 days) from the policy start date applies to treatments for Cataract, Hernia, Gallbladder stones (Cholecystectomy), and Joint Replacement.</p>

    <h2>4.1 Room Rent Sub-Limit</h2>
    <p>4.1 Standard Room Rent is capped at 1% of Sum Insured per day (INR 5,000 per day). If the insured opts for a higher room category, associated medical charges will be deducted proportionately.</p>

    <h2>4.2 Co-Payment and Claim Filing Limit</h2>
    <p>4.2 Complete claim documents (final itemized bill, discharge summary, and government ID proof) must be submitted within 30 days from the date of discharge.</p>

    <h2>5.1 Non-Payable Consumables</h2>
    <p>5.1 Non-medical administrative and disposable items including admission kit, sterile gloves, cotton, syringes, registration fees, and attendant charges are non-payable and deducted from the claim.</p>

    <h2>5.2 Permanent Exclusions</h2>
    <p>5.2 Cosmetic, aesthetic, or plastic surgery procedures (such as Rhinoplasty or liposuction) not necessitated by accidental trauma or malignancy are permanently excluded from coverage.</p>
    """

    medi_guard_html = """
    <style>
      body { font-family: sans-serif; font-size: 10.5pt; line-height: 1.45; color: #111827; }
      h1 { font-size: 16pt; color: #065f46; border-bottom: 1px solid #cbd5e1; padding-bottom: 6px; }
      h2 { font-size: 12pt; color: #0f172a; margin-top: 14px; }
      p { margin: 6px 0; }
    </style>
    <h1>MediGuard Gold Health Plan — Policy Terms (POL-MEDIGUARD-2026)</h1>
    <p><strong>Sum Insured:</strong> INR 600,000 | <strong>Co-payment:</strong> 10% | <strong>Filing Window:</strong> 30 days from discharge.</p>

    <h2>1.1 Definitions</h2>
    <p>1.1 Eligible Claim requires an itemized hospital bill, signed discharge summary, and valid policyholder identification matching policy records.</p>

    <h2>2.1 Inpatient Hospitalization Coverage</h2>
    <p>2.1 Covers inpatient surgery, ICU charges, anesthesia, diagnostics, and inpatient pharmacy expenses up to INR 600,000 subject to a mandatory 10% co-payment.</p>

    <h2>3.1 Initial 30-Day Waiting Period</h2>
    <p>3.1 Any non-accidental illness diagnosed or treated within the first 30 days of policy inception is not eligible for reimbursement.</p>

    <h2>3.2 24-Month Specific Illness Waiting Period</h2>
    <p>3.2 Cataract, Hernia repair, Cholelithiasis (Gallbladder removal), and Sinusitis procedures carry a 24-month waiting period from policy start date.</p>

    <h2>4.1 Room Rent Cap</h2>
    <p>4.1 Room rent is limited to 1% of Sum Insured per day (INR 6,000 per day). Exceeding this limit triggers a proportional deduction on non-pharmacy room-linked expenses.</p>

    <h2>5.1 Non-Payable Consumables</h2>
    <p>5.1 Disposable items such as gloves, syringes, admission kit, thermometer, and registration charges are non-payable items and excluded from payout.</p>

    <h2>5.2 Permanent Exclusions</h2>
    <p>5.2 Cosmetic procedures, experimental therapies, and outpatient dental whitening are permanently excluded.</p>
    """

    _render_html_to_pdf(POLICIES_DIR / "CareShield_Silver_Policy.pdf", care_shield_html, scanned=False)
    _render_html_to_pdf(POLICIES_DIR / "MediGuard_Gold_Policy.pdf", medi_guard_html, scanned=False)


def _bill_html(s: ClaimScenario) -> str:
    rows = "\n".join(
        f"<tr><td>{it.line_id}</td><td>{it.description}</td><td>{it.service_date}</td>"
        f"<td>{it.quantity:g}</td><td>INR {it.unit_price:,.2f}</td><td>INR {it.billed_amount:,.2f}</td></tr>"
        for it in s.line_items
    )
    return f"""
    <style>
      body {{ font-family: sans-serif; font-size: 9.8pt; color: #111827; }}
      h1 {{ font-size: 14pt; margin-bottom: 4px; }}
      table {{ width: 100%; border-collapse: collapse; margin-top: 10px; }}
      th, td {{ border: 1px solid #94a3b8; padding: 5px; text-align: left; font-size: 9pt; }}
      th {{ background-color: #f1f5f9; }}
      .meta p {{ margin: 3px 0; }}
    </style>
    <h1>{s.hospital_name} — Final Itemized Hospital Bill</h1>
    <div class="meta">
      <p><strong>Claim Ref:</strong> {s.claim_code} | <strong>Patient Name:</strong> {s.patient_name}</p>
      <p><strong>Policy Number:</strong> {s.policy_number} | <strong>Policy Start Date:</strong> {s.policy_start_date}</p>
      <p><strong>Admission Date:</strong> {s.admission_date} | <strong>Discharge Date:</strong> {s.discharge_date}</p>
      <p><strong>Room Category:</strong> {s.room_category} (INR {s.room_rent_per_day:,.2f}/day x {s.days_admitted} days)</p>
      <p><strong>Claim Submitted Date:</strong> {s.claim_submitted_date}</p>
    </div>
    <table>
      <thead>
        <tr><th>#</th><th>Description</th><th>Date</th><th>Qty</th><th>Unit Price</th><th>Amount</th></tr>
      </thead>
      <tbody>{rows}</tbody>
    </table>
    <p style="margin-top: 10px; font-size: 11pt;"><strong>Grand Total Billed: INR {s.declared_total_billed:,.2f}</strong></p>
    """


def _summary_html(s: ClaimScenario) -> str:
    return f"""
    <style>
      body {{ font-family: sans-serif; font-size: 10.5pt; line-height: 1.5; color: #111827; }}
      h1 {{ font-size: 14pt; border-bottom: 1px solid #cbd5e1; padding-bottom: 4px; }}
    </style>
    <h1>{s.hospital_name} — Discharge Summary</h1>
    <p><strong>Patient Name:</strong> {s.patient_name}</p>
    <p><strong>Policy Number:</strong> {s.policy_number}</p>
    <p><strong>Admission Date:</strong> {s.admission_date} | <strong>Discharge Date:</strong> {s.discharge_date}</p>
    <p><strong>Primary Diagnosis:</strong> {s.diagnosis}</p>
    <p><strong>Procedure Performed:</strong> {s.procedure or "Conservative medical management"}</p>
    <p><strong>Clinical Course:</strong> Patient was admitted for inpatient care, stabilized, and discharged in satisfactory condition.</p>
    """


def _id_html(s: ClaimScenario) -> str:
    return f"""
    <style>
      body {{ font-family: sans-serif; font-size: 10.5pt; border: 1px solid #64748b; padding: 14px; }}
      h2 {{ margin-top: 0; font-size: 13pt; }}
    </style>
    <h2>Government Identity Card (Synthetic Test ID)</h2>
    <p><strong>Full Name:</strong> {s.id_patient_name}</p>
    <p><strong>Policy Reference:</strong> {s.policy_number}</p>
    <p><strong>ID Number:</strong> SYN-ID-{s.claim_code}</p>
    """


def _build_scenarios() -> list[ClaimScenario]:
    """Return 10 dev scenarios and 6 heldout scenarios covering every failure mode."""
    return [
        # --- DEV SCENARIOS (POL-CARESHIELD-2026: limit 500k, room 5k/day, 0% copay) ---
        ClaimScenario(
            claim_code="CLM-DEV-001", split="dev", policy_id="POL-CARESHIELD-2026",
            policy_start_date="2024-01-10", patient_name="Arjun Mehta", id_patient_name="Arjun Mehta",
            policy_number="CS-991001", hospital_name="CityCare Hospital",
            diagnosis="Acute Appendicitis", procedure="Laparoscopic Appendectomy",
            admission_date="2026-04-02", discharge_date="2026-04-05", claim_submitted_date="2026-04-12",
            room_category="Semi-Private", room_rent_per_day=4500.0, days_admitted=3,
            declared_total_billed=68500.0,
            line_items=[
                BillItemSpec(1, "Semi-Private Room Charges", "2026-04-02", 3, 4500.0, 13500.0),
                BillItemSpec(2, "Laparoscopic Appendectomy Surgeon Fee", "2026-04-03", 1, 35000.0, 35000.0),
                BillItemSpec(3, "Anesthesia & OT Charges", "2026-04-03", 1, 14000.0, 14000.0),
                BillItemSpec(4, "Inpatient Pharmacy & IV Fluids", "2026-04-04", 1, 6000.0, 6000.0),
            ],
            include_discharge_summary=True, scanned_bill=False,
            expected_decision="approve", expected_clause="2.1", expected_issues=[],
            expected_approved_payout=68500.0,
        ),
        ClaimScenario(
            claim_code="CLM-DEV-002", split="dev", policy_id="POL-CARESHIELD-2026",
            policy_start_date="2023-06-01", patient_name="Priya Nair", id_patient_name="Priya Nair",
            policy_number="CS-991002", hospital_name="Metro Heart Institute",
            diagnosis="Community Acquired Pneumonia", procedure="Inpatient IV Antibiotic Therapy",
            admission_date="2026-05-10", discharge_date="2026-05-14", claim_submitted_date="2026-05-20",
            room_category="General Ward", room_rent_per_day=4000.0, days_admitted=4,
            declared_total_billed=42000.0,
            line_items=[
                BillItemSpec(1, "General Ward Room Rent", "2026-05-10", 4, 4000.0, 16000.0),
                BillItemSpec(2, "Chest X-Ray & Blood Culture", "2026-05-11", 1, 4500.0, 4500.0),
                BillItemSpec(3, "Physician Consultation Fees", "2026-05-12", 4, 1500.0, 6000.0),
                BillItemSpec(4, "IV Antibiotics & Nebulization", "2026-05-13", 1, 15500.0, 15500.0),
            ],
            include_discharge_summary=True, scanned_bill=False,
            expected_decision="approve", expected_clause="2.1", expected_issues=[],
            expected_approved_payout=42000.0,
        ),
        ClaimScenario(
            claim_code="CLM-DEV-003", split="dev", policy_id="POL-CARESHIELD-2026",
            policy_start_date="2024-03-15", patient_name="Karthik Raja", id_patient_name="Karthik Raja",
            policy_number="CS-991003", hospital_name="Sunrise Multispeciality",
            diagnosis="Dengue Fever with Thrombocytopenia", procedure="Platelet Monitoring & Supportive Care",
            admission_date="2026-06-01", discharge_date="2026-06-04", claim_submitted_date="2026-06-10",
            room_category="Standard Room", room_rent_per_day=4000.0, days_admitted=3,
            declared_total_billed=25500.0,
            line_items=[
                BillItemSpec(1, "Standard Room Rent", "2026-06-01", 3, 4000.0, 12000.0),
                BillItemSpec(2, "Complete Blood Count (CBC)", "2026-06-02", 1, 1200.0, 1200.0),
                BillItemSpec(3, "Complete Blood Count (CBC)", "2026-06-02", 1, 1200.0, 1200.0),  # Duplicate
                BillItemSpec(4, "Admission Kit & Sterile Gloves", "2026-06-01", 1, 1800.0, 1800.0),  # Non-payable
                BillItemSpec(5, "Inpatient Nursing & IV Fluids", "2026-06-03", 1, 9300.0, 9300.0),
            ],
            include_discharge_summary=True, scanned_bill=False,
            expected_decision="partial_approve", expected_clause="5.1",
            expected_issues=["duplicate_line_item", "non_payable_consumable"],
            expected_approved_payout=22500.0,
        ),
        ClaimScenario(
            claim_code="CLM-DEV-004", split="dev", policy_id="POL-CARESHIELD-2026",
            policy_start_date="2024-02-01", patient_name="Deepa Sharma", id_patient_name="Deepa Sharma",
            policy_number="CS-991004", hospital_name="Apollo Prime Care",
            diagnosis="Acute Gastroenteritis", procedure="Inpatient Fluid Resuscitation",
            admission_date="2026-07-01", discharge_date="2026-07-03", claim_submitted_date="2026-07-08",
            room_category="Deluxe Suite", room_rent_per_day=10000.0, days_admitted=2,
            declared_total_billed=30000.0,
            line_items=[
                BillItemSpec(1, "Deluxe Suite Room Charges", "2026-07-01", 2, 10000.0, 20000.0),  # 10k/day vs 5k cap
                BillItemSpec(2, "Doctor Visit & Nursing Charges", "2026-07-02", 1, 10000.0, 10000.0),  # Proportional 50%
            ],
            include_discharge_summary=True, scanned_bill=False,
            expected_decision="partial_approve", expected_clause="4.1",
            expected_issues=["room_rent_sublimit_exceeded"],
            expected_approved_payout=15000.0,
        ),
        ClaimScenario(
            claim_code="CLM-DEV-005", split="dev", policy_id="POL-CARESHIELD-2026",
            policy_start_date="2024-05-20", patient_name="Vikram Iyer", id_patient_name="Vikram Iyer",
            policy_number="CS-991005", hospital_name="Lakeside Clinic",
            diagnosis="Urinary Tract Infection", procedure="Inpatient Antibiotic Therapy",
            admission_date="2026-08-05", discharge_date="2026-08-07", claim_submitted_date="2026-08-12",
            room_category="Standard", room_rent_per_day=3500.0, days_admitted=2,
            declared_total_billed=22000.0,  # Line items actually sum to 19000!
            line_items=[
                BillItemSpec(1, "Standard Room Rent", "2026-08-05", 2, 3500.0, 7000.0),
                BillItemSpec(2, "Urine Culture & Ultrasound", "2026-08-06", 1, 4000.0, 4000.0),
                BillItemSpec(3, "Inpatient Medication", "2026-08-07", 1, 8000.0, 8000.0),
            ],
            include_discharge_summary=True, scanned_bill=False,
            expected_decision="partial_approve", expected_clause="2.1",
            expected_issues=["arithmetic_mismatch"],
            expected_approved_payout=19000.0,
        ),
        ClaimScenario(
            claim_code="CLM-DEV-006", split="dev", policy_id="POL-CARESHIELD-2026",
            policy_start_date="2024-01-01", patient_name="Sneha Verma", id_patient_name="Sneha Verma",
            policy_number="CS-991006", hospital_name="CityCare Hospital",
            diagnosis="Viral Fever", procedure=None,
            admission_date="2026-08-15", discharge_date="2026-08-17", claim_submitted_date="2026-08-22",
            room_category="Standard", room_rent_per_day=3500.0, days_admitted=2,
            declared_total_billed=15000.0,
            line_items=[
                BillItemSpec(1, "Standard Room Rent", "2026-08-15", 2, 3500.0, 7000.0),
                BillItemSpec(2, "Lab Panel & Medicines", "2026-08-16", 1, 8000.0, 8000.0),
            ],
            include_discharge_summary=False, scanned_bill=False,
            expected_decision="needs_info", expected_clause="4.2",
            expected_issues=["missing_discharge_summary"],
            expected_approved_payout=0.0,
        ),
        ClaimScenario(
            claim_code="CLM-DEV-007", split="dev", policy_id="POL-CARESHIELD-2026",
            policy_start_date="2026-08-01", patient_name="Rohan Das", id_patient_name="Rohan Das",
            policy_number="CS-991007", hospital_name="GreenValley Hospital",
            diagnosis="Acute Bronchitis", procedure="Inpatient Nebulization",
            admission_date="2026-08-14", discharge_date="2026-08-16", claim_submitted_date="2026-08-20",
            room_category="Standard", room_rent_per_day=3500.0, days_admitted=2,
            declared_total_billed=18000.0,
            line_items=[
                BillItemSpec(1, "Standard Room Rent", "2026-08-14", 2, 3500.0, 7000.0),
                BillItemSpec(2, "Pulmonology Care & Drugs", "2026-08-15", 1, 11000.0, 11000.0),
            ],
            include_discharge_summary=True, scanned_bill=False,
            expected_decision="reject", expected_clause="3.1",
            expected_issues=["initial_waiting_period_violation"],
            expected_approved_payout=0.0,
        ),
        ClaimScenario(
            claim_code="CLM-DEV-008", split="dev", policy_id="POL-CARESHIELD-2026",
            policy_start_date="2025-10-01", patient_name="Meenakshi S", id_patient_name="Meenakshi S",
            policy_number="CS-991008", hospital_name="VisionPlus Eye Hospital",
            diagnosis="Senile Cataract Right Eye", procedure="Phacoemulsification Cataract Surgery",
            admission_date="2026-07-10", discharge_date="2026-07-11", claim_submitted_date="2026-07-15",
            room_category="Daycare", room_rent_per_day=3000.0, days_admitted=1,
            declared_total_billed=38000.0,
            line_items=[
                BillItemSpec(1, "Daycare Bed Charges", "2026-07-10", 1, 3000.0, 3000.0),
                BillItemSpec(2, "Cataract Phaco Surgery & IOL Lens", "2026-07-10", 1, 35000.0, 35000.0),
            ],
            include_discharge_summary=True, scanned_bill=False,
            expected_decision="reject", expected_clause="3.2",
            expected_issues=["specific_disease_waiting_period"],
            expected_approved_payout=0.0,
        ),
        ClaimScenario(
            claim_code="CLM-DEV-009", split="dev", policy_id="POL-CARESHIELD-2026",
            policy_start_date="2023-01-01", patient_name="Ananya Kapoor", id_patient_name="Ananya Kapoor",
            policy_number="CS-991009", hospital_name="Aura Aesthetic Center",
            diagnosis="Elective Nasal Bridge Contouring", procedure="Cosmetic Rhinoplasty",
            admission_date="2026-09-01", discharge_date="2026-09-02", claim_submitted_date="2026-09-05",
            room_category="Standard", room_rent_per_day=4000.0, days_admitted=1,
            declared_total_billed=95000.0,
            line_items=[
                BillItemSpec(1, "Standard Room Rent", "2026-09-01", 1, 4000.0, 4000.0),
                BillItemSpec(2, "Cosmetic Rhinoplasty Procedure", "2026-09-01", 1, 91000.0, 91000.0),
            ],
            include_discharge_summary=True, scanned_bill=False,
            expected_decision="reject", expected_clause="5.2",
            expected_issues=["excluded_procedure"],
            expected_approved_payout=0.0,
        ),
        ClaimScenario(
            claim_code="CLM-DEV-010", split="dev", policy_id="POL-CARESHIELD-2026",
            policy_start_date="2024-01-01", patient_name="Suresh Babu", id_patient_name="Ramesh Babu",
            policy_number="CS-991010", hospital_name="CityCare Hospital",
            diagnosis="Lumbar Strain", procedure="Conservative Pain Management",
            admission_date="2026-09-12", discharge_date="2026-09-10", claim_submitted_date="2026-09-15",
            room_category="Standard", room_rent_per_day=3500.0, days_admitted=2,
            declared_total_billed=14000.0,
            line_items=[
                BillItemSpec(1, "Standard Room Rent", "2026-09-12", 2, 3500.0, 7000.0),
                BillItemSpec(2, "Physiotherapy & Analgesics", "2026-09-12", 1, 7000.0, 7000.0),
            ],
            include_discharge_summary=True, scanned_bill=False,
            expected_decision="reject", expected_clause="1.1",
            expected_issues=["invalid_date_order", "identity_mismatch"],
            expected_approved_payout=0.0,
        ),

        # --- HELD-OUT SCENARIOS (POL-MEDIGUARD-2026: limit 600k, room 6k/day, 10% copay) ---
        ClaimScenario(
            claim_code="CLM-HELD-001", split="heldout", policy_id="POL-MEDIGUARD-2026",
            policy_start_date="2023-05-01", patient_name="Nandini Krishnan", id_patient_name="Nandini Krishnan",
            policy_number="MG-501001", hospital_name="St. Jude Medical Trust",
            diagnosis="Calculus Cholecystitis", procedure="Lap. Cholecystectomy",
            admission_date="2026-06-10", discharge_date="2026-06-13", claim_submitted_date="2026-06-20",
            room_category="Twin Sharing", room_rent_per_day=5000.0, days_admitted=3,
            declared_total_billed=80000.0,
            line_items=[
                BillItemSpec(1, "Twin Sharing Ward Charges", "2026-06-10", 3, 5000.0, 15000.0),
                BillItemSpec(2, "Lap. Cholecystectomy Package", "2026-06-11", 1, 55000.0, 55000.0),
                BillItemSpec(3, "USG Abd & LFT Panel", "2026-06-10", 1, 10000.0, 10000.0),
            ],
            include_discharge_summary=True, scanned_bill=False,
            expected_decision="approve", expected_clause="2.1", expected_issues=[],
            expected_approved_payout=72000.0,  # 80000 minus 10% copay
        ),
        ClaimScenario(
            claim_code="CLM-HELD-002", split="heldout", policy_id="POL-MEDIGUARD-2026",
            policy_start_date="2024-04-01", patient_name="Harish Kumar", id_patient_name="Harish Kumar",
            policy_number="MG-501002", hospital_name="Kaveri Specialty Center",
            diagnosis="Enteric Fever", procedure="IV Ceftriaxone Course",
            admission_date="2026-07-15", discharge_date="2026-07-18", claim_submitted_date="2026-07-22",
            room_category="Standard", room_rent_per_day=4000.0, days_admitted=3,
            declared_total_billed=30000.0,
            line_items=[
                BillItemSpec(1, "Standard Bed Rent", "2026-07-15", 3, 4000.0, 12000.0),
                BillItemSpec(2, "CBC w/ diff & Widal", "2026-07-16", 1, 1500.0, 1500.0),
                BillItemSpec(3, "CBC w/ diff & Widal", "2026-07-16", 1, 1500.0, 1500.0),  # Duplicate
                BillItemSpec(4, "Registration Charges & Gloves", "2026-07-15", 1, 1000.0, 1000.0),  # Non-payable
                BillItemSpec(5, "Inpatient Pharmacy", "2026-07-17", 1, 14000.0, 14000.0),
            ],
            include_discharge_summary=True, scanned_bill=True,  # Image-only scanned PDF!
            expected_decision="partial_approve", expected_clause="5.1",
            expected_issues=["duplicate_line_item", "non_payable_consumable"],
            expected_approved_payout=24750.0,  # (30000 - 2500) * 0.90
        ),
        ClaimScenario(
            claim_code="CLM-HELD-003", split="heldout", policy_id="POL-MEDIGUARD-2026",
            policy_start_date="2025-11-01", patient_name="Lakshmi Narayan", id_patient_name="Lakshmi Narayan",
            policy_number="MG-501003", hospital_name="Apex Surgical Hospital",
            diagnosis="Left Inguinal Hernia", procedure="Laparoscopic Hernioplasty",
            admission_date="2026-08-10", discharge_date="2026-08-12", claim_submitted_date="2026-08-18",
            room_category="Standard", room_rent_per_day=4500.0, days_admitted=2,
            declared_total_billed=64000.0,
            line_items=[
                BillItemSpec(1, "Standard Room Rent", "2026-08-10", 2, 4500.0, 9000.0),
                BillItemSpec(2, "Hernioplasty Mesh & Surgery", "2026-08-11", 1, 55000.0, 55000.0),
            ],
            include_discharge_summary=True, scanned_bill=False,
            expected_decision="reject", expected_clause="3.2",
            expected_issues=["specific_disease_waiting_period"],
            expected_approved_payout=0.0,
        ),
        ClaimScenario(
            claim_code="CLM-HELD-004", split="heldout", policy_id="POL-MEDIGUARD-2026",
            policy_start_date="2024-01-01", patient_name="Farhan Ali", id_patient_name="Farhan Ali",
            policy_number="MG-501004", hospital_name="Beacon Memorial",
            diagnosis="Asthma Exacerbation", procedure=None,
            admission_date="2026-09-02", discharge_date="2026-09-04", claim_submitted_date="2026-09-09",
            room_category="Standard", room_rent_per_day=4000.0, days_admitted=2,
            declared_total_billed=20000.0,
            line_items=[
                BillItemSpec(1, "Standard Room Rent", "2026-09-02", 2, 4000.0, 8000.0),
                BillItemSpec(2, "Nebulizer & Steroids", "2026-09-03", 1, 12000.0, 12000.0),
            ],
            include_discharge_summary=False, scanned_bill=False,
            expected_decision="needs_info", expected_clause="1.1",
            expected_issues=["missing_discharge_summary"],
            expected_approved_payout=0.0,
        ),
        ClaimScenario(
            claim_code="CLM-HELD-005", split="heldout", policy_id="POL-MEDIGUARD-2026",
            policy_start_date="2024-02-01", patient_name="Ritu Bose", id_patient_name="Ritu Bose",
            policy_number="MG-501005", hospital_name="Heritage Care Hospital",
            diagnosis="Acute Vertigo", procedure="Neurology Inpatient Evaluation",
            admission_date="2026-09-10", discharge_date="2026-09-12", claim_submitted_date="2026-09-15",
            room_category="VIP Suite", room_rent_per_day=12000.0, days_admitted=2,
            declared_total_billed=44000.0,
            line_items=[
                BillItemSpec(1, "VIP Suite Room Charges", "2026-09-10", 2, 12000.0, 24000.0),  # 12k/day vs 6k cap
                BillItemSpec(2, "Neurology Consult & MRI", "2026-09-11", 1, 20000.0, 20000.0),
            ],
            include_discharge_summary=True, scanned_bill=False,
            expected_decision="partial_approve", expected_clause="4.1",
            expected_issues=["room_rent_sublimit_exceeded"],
            expected_approved_payout=19800.0,  # 50% of 44000 = 22000, minus 10% copay = 19800
        ),
        ClaimScenario(
            claim_code="CLM-HELD-006", split="heldout", policy_id="POL-MEDIGUARD-2026",
            policy_start_date="2024-06-01", patient_name="Manoj Tiwari", id_patient_name="Manoj Tiwari",
            policy_number="MG-501006", hospital_name="CareFirst Hospital",
            diagnosis="Lower Respiratory Infection", procedure="Inpatient Monitoring",
            admission_date="2026-10-01", discharge_date="2026-10-03", claim_submitted_date="2026-10-06",
            room_category="Standard", room_rent_per_day=4500.0, days_admitted=2,
            declared_total_billed=21000.0,
            line_items=[
                BillItemSpec(1, "Standard Room Rent", "2026-10-01", 2, 4500.0, 9000.0),
                BillItemSpec(2, "Antibiotics & Diagnostics", "2026-10-02", 1, 12000.0, 12000.0),
            ],
            include_discharge_summary=True, scanned_bill=True,  # Second scanned PDF!
            expected_decision="approve", expected_clause="2.1", expected_issues=[],
            expected_approved_payout=18900.0,  # 21000 minus 10% copay
        ),
    ]


def generate_all() -> tuple[int, int]:
    """Generate policy PDFs, claim PDFs, and ground-truth evaluation labels."""
    generate_policies()
    scenarios = _build_scenarios()
    EVAL_DIR.mkdir(parents=True, exist_ok=True)

    dev_count = 0
    heldout_count = 0

    for s in scenarios:
        claim_folder = CLAIMS_DIR / s.split / s.claim_code
        _render_html_to_pdf(claim_folder / "hospital_bill.pdf", _bill_html(s), scanned=s.scanned_bill)
        if s.include_discharge_summary:
            _render_html_to_pdf(claim_folder / "discharge_summary.pdf", _summary_html(s), scanned=False)
        _render_html_to_pdf(claim_folder / "id_proof.pdf", _id_html(s), scanned=False)

        label_payload = asdict(s)
        (EVAL_DIR / f"{s.claim_code}.json").write_text(json.dumps(label_payload, indent=2), encoding="utf-8")

        if s.split == "dev":
            dev_count += 1
        else:
            heldout_count += 1

    return dev_count, heldout_count


if __name__ == "__main__":
    dev_n, held_n = generate_all()
    print(f"Generated 2 policy PDFs, {dev_n} dev claims, and {held_n} heldout claims.")
