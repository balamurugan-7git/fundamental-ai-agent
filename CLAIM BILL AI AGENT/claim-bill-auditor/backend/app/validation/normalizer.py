"""Normalizes messy hospital diagnoses, procedures, and line items to policy categories."""

from __future__ import annotations

import re
from pathlib import Path
import yaml
from pydantic import BaseModel, Field

from app.config import BACKEND_DIR
from app.llm import call_llm
from app.schemas import ClaimData

POLICY_CONFIG_DIR = BACKEND_DIR / "app" / "validation" / "policy_config"

# Deterministic synonym groups so offline unit tests and fast paths map medical shorthand cleanly.
_CONDITION_SYNONYMS: dict[str, list[str]] = {
    "cataract": ["cataract", "phacoemulsification", "phaco", "iol lens"],
    "hernia": ["hernia", "hernioplasty", "inguinal"],
    "gallbladder": ["gallbladder", "cholelithiasis", "cholecystitis", "cholecystectomy", "calculus"],
    "joint replacement": ["joint replacement", "arthroplasty", "knee replacement", "hip replacement"],
    "sinusitis": ["sinusitis", "fess", "sinus"],
    "cosmetic": ["cosmetic", "aesthetic", "rhinoplasty", "liposuction", "plastic surgery", "whitening"],
}

_CONSUMABLE_HINTS = (
    "glove", "syringe", "admission kit", "cotton", "thermometer",
    "registration", "attendant", "bandage", "mask", "apron", "sanitizer",
)
_ROOM_HINTS = ("room", "ward", "bed", "suite", "icu")
_PHARMACY_HINTS = ("pharmacy", "medicine", "drug", "antibiotic", "iv fluid")


class NormalizedClaim(BaseModel):
    """ClaimData enriched with standardized policy categories."""

    claim_data: ClaimData
    matched_waiting_conditions: list[str] = Field(default_factory=list)
    matched_exclusions: list[str] = Field(default_factory=list)
    is_accidental_injury: bool = False
    line_item_categories: dict[int, str] = Field(default_factory=dict)


class _LLMNormResult(BaseModel):
    matched_waiting_conditions: list[str] = Field(default_factory=list)
    matched_exclusions: list[str] = Field(default_factory=list)
    is_accidental_injury: bool = False
    consumable_line_ids: list[int] = Field(default_factory=list)
    room_line_ids: list[int] = Field(default_factory=list)


def load_policy_config(policy_id: str, config_dir: Path | None = None) -> dict:
    """Load per-policy YAML numeric rules and keywords."""
    target_dir = config_dir or POLICY_CONFIG_DIR
    yaml_path = target_dir / f"{policy_id}.yaml"
    if not yaml_path.exists():
        raise FileNotFoundError(f"Policy config not found: {yaml_path}")
    return yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}


def _text_matches_target(clinical_text: str, target_phrase: str) -> bool:
    """Match a policy condition/exclusion phrase against hospital clinical text via synonyms."""
    clinical_low = clinical_text.lower()
    target_low = target_phrase.lower().strip()
    if target_low in clinical_low:
        return True

    # Check synonym clusters shared between clinical_low and target_low.
    for _, synonyms in _CONDITION_SYNONYMS.items():
        target_in_cluster = any(s in target_low for s in synonyms)
        clinical_in_cluster = any(s in clinical_low for s in synonyms)
        if target_in_cluster and clinical_in_cluster:
            return True

    # Fallback: match significant words (>= 5 chars) when phrases have modifiers like "Cosmetic procedures".
    target_tokens = [t for t in re.findall(r"[a-z]+", target_low) if len(t) >= 5 and t not in {"procedures", "repair", "stones", "therapies"}]
    return any(tok in clinical_low for tok in target_tokens)


def normalize_claim(claim_data: ClaimData, policy_cfg: dict, use_llm: bool = False) -> NormalizedClaim:
    """Map hospital shorthand in diagnosis, procedure, and line items to policy categories."""
    clinical_text = f"{claim_data.diagnosis or ''} {claim_data.procedure or ''}".strip()
    lower_clinical = clinical_text.lower()
    is_accident = any(word in lower_clinical for word in ("accident", "trauma", "fracture from fall", "rta"))

    waiting_matches = [
        cond
        for cond in policy_cfg.get("specific_waiting_conditions", [])
        if _text_matches_target(clinical_text, cond)
    ]
    exclusion_matches = [
        excl
        for excl in policy_cfg.get("excluded_keywords", [])
        if _text_matches_target(clinical_text, excl)
    ]

    non_payable_kws = [kw.lower() for kw in policy_cfg.get("non_payable_keywords", [])]
    line_cats: dict[int, str] = {}
    for item in claim_data.line_items:
        desc_low = item.description.lower()
        if any(kw in desc_low for kw in non_payable_kws) or any(h in desc_low for h in _CONSUMABLE_HINTS):
            line_cats[item.line_id] = "non_payable_consumable"
        elif any(h in desc_low for h in _ROOM_HINTS):
            line_cats[item.line_id] = "room_rent"
        elif any(h in desc_low for h in _PHARMACY_HINTS):
            line_cats[item.line_id] = "pharmacy"
        else:
            line_cats[item.line_id] = "medical_service"

    # Optional Gemini semantic mapping for unseen abbreviations when deterministic pass finds nothing.
    if use_llm and clinical_text:
        item_lines = "\n".join(f"{it.line_id}: {it.description}" for it in claim_data.line_items)
        system_prompt = (
            "Map the hospital diagnosis, procedure, and bill line items strictly to the listed policy categories. "
            "Only include a condition or exclusion if clinically equivalent."
        )
        user_prompt = (
            f"Clinical text: {clinical_text}\n"
            f"Policy specific-waiting conditions: {policy_cfg.get('specific_waiting_conditions', [])}\n"
            f"Policy exclusions: {policy_cfg.get('excluded_keywords', [])}\n"
            f"Policy non-payable keywords: {policy_cfg.get('non_payable_keywords', [])}\n"
            f"Bill items:\n{item_lines}"
        )
        llm_norm = call_llm(system_prompt, user_prompt, schema=_LLMNormResult, trace_name="normalize_claim")
        for cond in llm_norm.matched_waiting_conditions:
            if cond not in waiting_matches:
                waiting_matches.append(cond)
        for excl in llm_norm.matched_exclusions:
            if excl not in exclusion_matches:
                exclusion_matches.append(excl)
        is_accident = is_accident or llm_norm.is_accidental_injury
        for lid in llm_norm.consumable_line_ids:
            line_cats[lid] = "non_payable_consumable"
        for lid in llm_norm.room_line_ids:
            line_cats[lid] = "room_rent"

    return NormalizedClaim(
        claim_data=claim_data,
        matched_waiting_conditions=waiting_matches,
        matched_exclusions=exclusion_matches,
        is_accidental_injury=is_accident,
        line_item_categories=line_cats,
    )
