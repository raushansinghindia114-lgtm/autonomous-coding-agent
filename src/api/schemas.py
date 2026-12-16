from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator


class NewJob(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    problem: str = Field(min_length=1, max_length=16000)
    num_tests: int = Field(default=6, ge=1, le=10)

    @field_validator("problem")
    @classmethod
    def valid_text(cls, value):
        if "\x00" in value:
            raise ValueError("Invalid character")
        return value


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    review_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    approved: StrictBool


class JobSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    status: str
    created_at: datetime
    updated_at: datetime


class JobView(JobSummary):
    problem: str
    num_tests: int
    review: dict | None
    result: dict | None


class RunSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    status: str
    model_name: str
    created_at: datetime
    finished_at: datetime | None
    execution_time: float | None


class RunView(RunSummary):
    problem: str
    usage: dict | None = None


class AttemptView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    attempt_number: int
    code: str
    score: float | None
    generation_time: float
    evaluation_time: float
