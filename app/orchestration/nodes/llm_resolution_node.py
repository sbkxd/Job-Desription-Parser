"""LangGraph node for running Gemini-based fallback resolution on flagged skills."""

import re
import time
from typing import Any, Dict, List, Optional

from app.ai import LLMProvider, PromptManager, get_llm_provider
from app.orchestration.schemas.schemas import (
    AmbiguousSkillSchema,
    ReviewAssistanceSchema,
)
from app.orchestration.state.state import PipelineState


def _get_skill_context(raw_doc: str, skill: str) -> str:
    """Extract a sentence or context snippet containing the skill name."""
    if not raw_doc or not skill:
        return ""

    pattern = re.compile(rf"([^.?!]*\b{re.escape(skill)}\b[^.?!]*)", re.IGNORECASE)
    match = pattern.search(raw_doc)
    if match:
        return match.group(1).strip()

    idx = raw_doc.lower().find(skill.lower())
    if idx != -1:
        start = max(0, idx - 100)
        end = min(len(raw_doc), idx + 100 + len(skill))
        return raw_doc[start:end].strip()

    return ""


async def llm_resolution_node(
    state: PipelineState,
    provider: Optional[LLMProvider] = None,
) -> Dict[str, Any]:
    """Resolve low-confidence and out-of-taxonomy skills using the central Gemini provider."""
    start_time = time.perf_counter()
    raw_doc = state.get("raw_document") or ""
    review_res = state.get("review_result") or {}
    flagged_skills = review_res.get("flagged_skills") or []

    llm = provider or get_llm_provider()
    builder = PromptManager()
    resolutions: List[Dict[str, Any]] = []

    for fs in flagged_skills:
        skill_name = fs.get("raw_skill", "")
        reason = fs.get("reason", "")
        context = _get_skill_context(raw_doc, skill_name)

        resolution_item: Dict[str, Any] = {
            "raw_skill": skill_name,
            "reason": reason,
            "context": context,
        }

        try:
            if reason == "OUT_OF_TAXONOMY":
                prompt = builder.build_review_assistance_prompt(
                    skill=skill_name, context=context, review_reason=reason
                )
                res_review = await llm.generate_structured(
                    prompt=prompt,
                    schema=ReviewAssistanceSchema,
                    prompt_version="review_assistance_v1",
                )
                resolution_item["category"] = res_review.category
                resolution_item["suggested_confidence"] = res_review.confidence
            else:
                candidates = [fs.get("normalized_skill") or skill_name]
                prompt = builder.build_ambiguous_skill_prompt(
                    skill=skill_name, context=context, candidates=candidates
                )
                res_ambig = await llm.generate_structured(
                    prompt=prompt,
                    schema=AmbiguousSkillSchema,
                    prompt_version="ambiguous_skill_resolution_v1",
                )
                resolution_item["recommended_match"] = (
                    res_ambig.selected_skill or fs.get("normalized_skill")
                )
                resolution_item["resolution_reason"] = (
                    res_ambig.reason or "Gemini fallback matching"
                )
        except Exception as e:
            resolution_item["error"] = str(e)

        resolutions.append(resolution_item)

    duration_ms = (time.perf_counter() - start_time) * 1000.0

    return {
        "llm_result": {
            "resolutions": resolutions,
        },
        "execution_metadata": {
            "llm_resolution_duration_ms": duration_ms,
        },
    }
