"""Data preparation requirement contract, shared by root and model-input needs."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")

class ModelSource(Contract):
    id: str | None = None
    input_role: str | None = None
    parameters: dict = Field(default_factory=dict)

class RequirementSource(Contract):
    kind: Literal["user_goal", "model_input"] = "user_goal"
    original_text: str | None = None
    parent_requirement_id: str | None = None
    model: ModelSource = Field(default_factory=ModelSource)

    @model_validator(mode="after")
    def check_model(self):
        if self.kind == "model_input" and not all(
            x and x.strip() for x in (self.parent_requirement_id, self.model.id, self.model.input_role)
        ):
            raise ValueError("Model input requires parent requirement, model ID and input role")
        return self

class DataSemantics(Contract):
    name: str | None = None
    concept_id: str | None = None
    description: str | None = None
    domain: list[str] = Field(default_factory=list)
    purpose: str | None = None

class SpatialExtent(Contract):
    name: str | None = None
    boundary_resource_id: str | None = None
    description: str | None = None

class TemporalExtent(Contract):
    start: str | None = None
    end: str | None = None
    description: str | None = None

class AvailableResources(Contract):
    dataset_ids: list[str] = Field(default_factory=list)
    model_ids: list[str] = Field(default_factory=list)

class UnresolvedItem(Contract):
    description: str = Field(min_length=1)
    blocking: bool
    field: Literal['target_data', 'study_area'] | None = None

class AdditionalInformation(Contract):
    constraints: list[str] = Field(default_factory=list)
    preferences: list[str] = Field(default_factory=list)
    unresolved: list[UnresolvedItem] = Field(default_factory=list)

class DataRequirement(Contract):
    schema_version: Literal["0.2"] = "0.2"
    id: str = Field(min_length=1, pattern=r"\S")
    source: RequirementSource = Field(default_factory=RequirementSource)
    semantics: DataSemantics = Field(default_factory=DataSemantics)
    spatial_extent: SpatialExtent = Field(default_factory=SpatialExtent)
    temporal_extent: TemporalExtent = Field(default_factory=TemporalExtent)
    geographic_environment: str | None = None
    requirements: str | None = None
    available_resources: AvailableResources = Field(default_factory=AvailableResources)
    additional_information: AdditionalInformation = Field(default_factory=AdditionalInformation)

    @property
    def ready_for_reasoning(self) -> bool:
        """Structural readiness, not suitability or executability."""
        return bool(self.semantics.description and self.semantics.description.strip()) and not any(
            x.blocking for x in self.additional_information.unresolved)

    @model_validator(mode="after")
    def check_target(self):
        if not (self.semantics.description and self.semantics.description.strip()) and not any(
            x.blocking for x in self.additional_information.unresolved
        ):
            raise ValueError("An unspecified target requires a blocking unresolved item")
        if self.source.parent_requirement_id == self.id:
            raise ValueError("A requirement cannot be its own parent")
        return self

# Import compatibility only: old v0.1 payloads are intentionally rejected.
StructuredProblem = DataRequirement
