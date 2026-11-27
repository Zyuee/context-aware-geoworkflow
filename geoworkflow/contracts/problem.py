"""Initial intent contract. Unknown requirements remain unspecified."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Statement(Contract):
    value: str = Field(min_length=1)
    origin: Literal["user", "interpretation"]
    evidence: str = Field(min_length=1)


class Requirement(Statement):
    attribute: str = Field(min_length=1)


class TargetData(Contract):
    id: str = Field(min_length=1)
    description: Statement
    requirements: list[Requirement] = Field(default_factory=list)


class TaskContext(Contract):
    purpose: Statement | None = None
    study_area: Statement | None = None
    time_scope: Statement | None = None
    provided_resources: list[Statement] = Field(default_factory=list)
    constraints: list[Statement] = Field(default_factory=list)


class Clarification(Contract):
    question: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    blocking: bool


class StructuredProblem(Contract):
    schema_version: Literal["0.1"] = "0.1"
    source_text: str = Field(min_length=1)
    status: Literal["ready_for_reasoning", "needs_clarification"]
    targets: list[TargetData] = Field(default_factory=list)
    context: TaskContext = Field(default_factory=TaskContext)
    clarifications: list[Clarification] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_consistency(self):
        ids = [target.id for target in self.targets]
        if len(ids) != len(set(ids)):
            raise ValueError("Target IDs must be unique")
        blocked = any(item.blocking for item in self.clarifications)
        if self.status == "ready_for_reasoning" and (not self.targets or blocked):
            raise ValueError("Ready problems require targets and no blocking questions")
        if self.status == "needs_clarification" and not blocked:
            raise ValueError("Clarification status requires a blocking question")
        statements = []
        for target in self.targets:
            statements.extend([target.description, *target.requirements])
        statements.extend(item for item in (
            self.context.purpose, self.context.study_area, self.context.time_scope
        ) if item is not None)
        statements.extend(self.context.provided_resources)
        statements.extend(self.context.constraints)
        for item in statements:
            if item.origin == "user" and item.evidence not in self.source_text:
                raise ValueError("User statements must cite an exact source excerpt")
        return self
