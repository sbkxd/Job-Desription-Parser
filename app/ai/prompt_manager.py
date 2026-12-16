"""Central versioned prompt loader and formatter."""

import os
from typing import Any, Dict, List

DEFAULT_PROMPTS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "orchestration",
    "prompts",
)


class PromptManager:
    """Loads versioned prompt templates and formats structured inputs."""

    def __init__(self, prompts_dir: str = DEFAULT_PROMPTS_DIR) -> None:
        self.prompts_dir = prompts_dir

    def load_template(self, filename: str) -> str:
        """Load a prompt template file from disk."""
        path = os.path.join(self.prompts_dir, filename)
        with open(path, "r", encoding="utf-8") as f:
            return f.read()

    def build_ambiguous_skill_prompt(
        self, skill: str, context: str, candidates: List[str]
    ) -> str:
        """Construct prompt for resolving an ambiguous tech skill mapping."""
        template = self.load_template("ambiguous_skill_resolution.md")
        return template.format(
            skill=skill, context=context, candidates=", ".join(candidates)
        )

    def build_taxonomy_disambiguation_prompt(
        self, skill: str, context: str, candidates: List[Dict[str, Any]]
    ) -> str:
        """Construct prompt for ESCO taxonomy candidate disambiguation."""
        template = self.load_template("taxonomy_disambiguation.md")
        return template.format(skill=skill, context=context, candidates=str(candidates))

    def build_review_assistance_prompt(
        self, skill: str, context: str, review_reason: str
    ) -> str:
        """Construct prompt for out-of-taxonomy skill categorization."""
        template = self.load_template("review_assistance.md")
        return template.format(
            skill=skill, context=context, review_reason=review_reason
        )
