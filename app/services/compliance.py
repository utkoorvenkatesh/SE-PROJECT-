"""Auditor logic: map requirements to knowledge-base controls, raise risks, build traceability.

Mappings are reviewable suggestions, never legal determinations.
"""
from __future__ import annotations

from app.schemas import Category, ComplianceMapping, Requirement, RiskEntry, TraceabilityRecord
from app.services.knowledge import KNOWLEDGE_SOURCES, in_scope

RISK_BY_CATEGORY = {
    Category.SECURITY: ("Security", "High", "Security controls require security-owner approval."),
    Category.PRIVACY: ("Privacy", "High", "Personal-data handling requires privacy and compliance review."),
    Category.REGULATORY: ("Compliance", "High", "Regulatory applicability must be confirmed by compliance."),
    Category.AUDIT: ("Compliance", "Medium", "Auditability and retained evidence require control-owner review."),
    Category.INTEGRATION: ("Integration", "Medium", "External or legacy interfaces require resilience and ownership review."),
}


def map_requirement(requirement: Requirement, scope: str) -> list[ComplianceMapping]:
    """A control applies when the requirement cites it or mentions one of its terms."""
    cited = {item.document_id for item in requirement.evidence}
    text = requirement.statement.lower()
    return [
        ComplianceMapping(
            control_id=source["id"], source_title=f"{source['name']} ({source['version']})", source_url=source["source_url"],
            jurisdiction=source["jurisdiction"], applicability=f"Confirm scope with the {source['authority']} compliance owner.",
            rationale="Cited as evidence." if source["id"] in cited else "Mentions: " + ", ".join(t for t in source["terms"] if t in text),
        )
        for source in KNOWLEDGE_SOURCES
        if in_scope(source, scope) and (source["id"] in cited or any(term in text for term in source["terms"]))
    ]


def analyse(requirements: list[Requirement], scope: str = "Multiple") -> tuple[list[RiskEntry], list[TraceabilityRecord]]:
    risks: list[RiskEntry] = []
    traceability: list[TraceabilityRecord] = []
    for requirement in requirements:
        requirement.compliance_mappings = map_requirement(requirement, scope)
        if requirement.compliance_mappings and not requirement.applicable_policy:
            requirement.applicable_policy = "; ".join(item.control_id for item in requirement.compliance_mappings)
        for category in requirement.categories:
            if category in RISK_BY_CATEGORY:
                kind, level, rationale = RISK_BY_CATEGORY[category]
                risks.append(RiskEntry(
                    id=f"RISK-{len(risks) + 1:03d}", requirement_id=requirement.id, title=f"{kind} risk for {requirement.id}",
                    category=kind, level=level, rationale=rationale,
                    mitigation="Define a measurable control, test evidence, accountable owner, and approval gate.",
                    owner_role="Compliance officer" if kind in {"Compliance", "Privacy"} else "Security / technical owner",
                ))
        for evidence in requirement.evidence:
            traceability.append(TraceabilityRecord(
                requirement_id=requirement.id, source_document=evidence.document_name, source_chunk_id=evidence.chunk_id,
                control_ids=[mapping.control_id for mapping in requirement.compliance_mappings],
                risk_ids=[risk.id for risk in risks if risk.requirement_id == requirement.id],
            ))
    return risks, traceability
