"""Task-specific knowledge injection seam; retrieval is not implemented."""
from typing import Protocol
from pydantic import Field
from geoworkflow.contracts.problem import Contract

class KnowledgeRecord(Contract):
    reference: str = Field(min_length=1)
    content: str = Field(min_length=1)

class KnowledgeContext(Contract):
    domain_knowledge: list[KnowledgeRecord] = Field(default_factory=list)
    study_area_evidence: list[KnowledgeRecord] = Field(default_factory=list)
    environment_guidance: list[KnowledgeRecord] = Field(default_factory=list)

class IntentKnowledgeProvider(Protocol):
    def get_context(self, *, user_text: str) -> KnowledgeContext:
        """Select relevant knowledge and evidence for the current user task."""
        ...
