from __future__ import annotations

import re

from donor_agent.models import Opportunity


def score_opportunity(opp: Opportunity) -> Opportunity:
    text = f"{opp.title} {opp.snippet}".lower()
    score = 35
    reasons: list[str] = []

    if _matches_any(text, ["edtech", "education", "learning", "skills", "tvet"]):
        score += 20
        reasons.append("Strong education/skills relevance")

    if _matches_any(text, ["job", "employment", "workforce", "livelihood", "jobtech"]):
        score += 18
        reasons.append("Strong jobs/employment relevance")

    if _matches_any(text, ["africa", "sub-saharan", "east africa", "uganda"]):
        score += 16
        reasons.append("Geography includes Africa/Uganda")

    if _matches_any(text, ["grant", "funding", "open call", "call for applications", "accelerator"]):
        score += 8
        reasons.append("Clearly a live funding opportunity")

    if _matches_any(text, ["seed", "pre-seed", "early-stage", "social enterprise", "impact"]):
        score += 6
        reasons.append("Can fit early-stage impact venture profiles")

    demographic_mismatch_patterns = [
        r"\bwomen only\b",
        r"\bfemale founders? only\b",
        r"\byouth only\b",
        r"\bunder\s*35\b",
        r"\bunder\s*30\b",
        r"\bdisabilit(y|ies) led only\b",
    ]
    if any(re.search(p, text) for p in demographic_mismatch_patterns):
        score -= 35
        reasons.append("Demographic criteria likely mismatch")

    age_mismatch_patterns = [
        r"\bless than\s*3\s*years\b",
        r"\bunder\s*3\s*years\b",
        r"\bmust be\s*3\s*years old or less\b",
        r"\bstartup age limit\b",
    ]
    if any(re.search(p, text) for p in age_mismatch_patterns):
        score -= 30
        reasons.append("Company age requirement likely mismatch (Ablestate is 7 years)")

    if _matches_any(text, ["series a", "series b", "arr", "revenue >", "minimum annual revenue"]):
        score -= 12
        reasons.append("May require stronger revenue/traction than current stage")

    score = max(0, min(100, score))
    opp.fit_score = score
    opp.fit_label = _score_label(score)

    if not reasons:
        reasons.append("General relevance; needs manual review")
    opp.reasons = reasons[:4]

    opp.deadline_hint = _deadline_hint(text)
    return opp


def _score_label(score: int) -> str:
    if score >= 75:
        return "high"
    if score >= 55:
        return "medium"
    return "low"


def _matches_any(text: str, terms: list[str]) -> bool:
    return any(term in text for term in terms)


def _deadline_hint(text: str) -> str:
    m = re.search(r"(deadline|apply by|closes?)\s*[:\-]?\s*([a-z]{3,9}\s+\d{1,2}(,\s*\d{4})?)", text)
    if m:
        return m.group(0)
    return ""
