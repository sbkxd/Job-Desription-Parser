"""Deterministic evidence and provenance validation service."""

from __future__ import annotations

from typing import Sequence

from app.models.models import ResumeFact
from app.tailoring.schemas import EvidenceValidationResult, TailoredResumeContent


class EvidenceValidationService:
    """Validates that every generated resume claim is backed by owned, valid facts."""

    @staticmethod
    def validate(
        content: TailoredResumeContent,
        facts: Sequence[ResumeFact],
        *,
        user_id: str,
        master_resume_id: str,
    ) -> EvidenceValidationResult:
        fact_map: dict[str, ResumeFact] = {str(f.id): f for f in facts}
        supported: list[str] = []
        unsupported: list[str] = []
        errors: list[str] = []

        for claim in content.all_claims():
            if not claim.source_fact_ids:
                unsupported.append(claim.claim_text)
                errors.append(
                    f"Claim '{claim.claim_text[:60]}' has no source_fact_ids."
                )
                continue

            claim_valid = True
            for fid in claim.source_fact_ids:
                fact = fact_map.get(fid)
                if fact is None:
                    claim_valid = False
                    errors.append(
                        f"Claim '{claim.claim_text[:60]}' references unknown fact '{fid}'."
                    )
                    break
                if fact.user_id != user_id:
                    claim_valid = False
                    errors.append(f"Fact '{fid}' does not belong to user '{user_id}'.")
                    break
                if (
                    fact.source_resume_id != master_resume_id
                    and not fact.is_user_clarification
                ):
                    claim_valid = False
                    errors.append(
                        f"Fact '{fid}' does not belong to master resume '{master_resume_id}'."
                    )
                    break

            if claim_valid:
                supported.append(claim.claim_text)
            else:
                unsupported.append(claim.claim_text)

        return EvidenceValidationResult(
            passed=len(unsupported) == 0 and len(errors) == 0,
            supported_claims=supported,
            unsupported_claims=unsupported,
            errors=errors,
        )
