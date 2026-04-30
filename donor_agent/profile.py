from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class VentureProfile:
    name: str
    country: str
    region: str
    sectors: tuple[str, ...]
    company_age_years: int
    revenue_stage: str
    fundraising_experience: str
    founder_gender: str
    founder_age: int
    founder_special_tags: tuple[str, ...]
    traction_summary: str


ABLESTATE_PROFILE = VentureProfile(
    name="Ablestate",
    country="Uganda",
    region="Africa",
    sectors=("JobTech", "EdTech"),
    company_age_years=7,
    revenue_stage="low_revenue",
    fundraising_experience="never_raised",
    founder_gender="male",
    founder_age=36,
    founder_special_tags=(),
    traction_summary=(
        "handful of jobs created; local partnerships in Uganda; several competitors"
    ),
)


def profile_text() -> str:
    p = ABLESTATE_PROFILE
    return (
        f"Company: {p.name}\n"
        f"Country: {p.country}\n"
        f"Sectors: {', '.join(p.sectors)}\n"
        f"Age of company: {p.company_age_years} years\n"
        f"Revenue: {p.revenue_stage}\n"
        f"Fundraising experience: {p.fundraising_experience}\n"
        f"Founder: {p.founder_gender}, age {p.founder_age}\n"
        f"Special tags: {', '.join(p.founder_special_tags) or 'none'}\n"
        f"Traction: {p.traction_summary}\n"
    )
