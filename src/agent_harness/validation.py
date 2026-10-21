"""Reusable field constraints, model policies, and raw boundary validation."""

import json
from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictStr,
    TypeAdapter,
    ValidationError,
)

from agent_harness.schema import JSONObject


class StrictModel(BaseModel):
    """Validate declared fields strictly and reject unknown fields."""

    model_config = ConfigDict(strict=True, extra="forbid")


class FrozenModel(StrictModel):
    """Validate defaults and prevent field reassignment on data snapshots."""

    model_config = ConfigDict(frozen=True, validate_default=True)


def _require_nonblank(value: str) -> str:
    if not value.strip():
        raise ValueError("Value must be a nonblank string.")
    return value


PositiveInteger = Annotated[int, Field(strict=True, gt=0)]
type NonnegativeInteger = Annotated[int, Field(strict=True, ge=0)]
type NonnegativeFiniteSeconds = Annotated[
    float,
    Field(strict=True, ge=0, allow_inf_nan=False),
]
NonemptyString = Annotated[str, Field(strict=True, min_length=1)]
NonblankString = Annotated[
    NonemptyString,
    AfterValidator(_require_nonblank),
]

_NONBLANK_STRING = TypeAdapter(NonblankString)
_POSITIVE_INTEGER = TypeAdapter(PositiveInteger)
_NONNEGATIVE_INTEGER = TypeAdapter(NonnegativeInteger)
_SECONDS = TypeAdapter(NonnegativeFiniteSeconds)
_STRING = TypeAdapter(StrictStr)
_JSON_OBJECT = TypeAdapter(JSONObject)


def require_nonblank_string(value: object, *, name: str) -> str:
    """Apply the shared constraint to a raw boundary value without trimming it."""
    try:
        return _NONBLANK_STRING.validate_python(value)
    except ValidationError as error:
        raise ValueError(f"{name} must be a nonblank string.") from error


def require_positive_integer(value: object, *, name: str) -> int:
    try:
        return _POSITIVE_INTEGER.validate_python(value)
    except ValidationError as error:
        raise ValueError(f"{name} must be a positive integer.") from error


def require_nonnegative_integer(value: object, *, name: str) -> int:
    """Validate a named raw count without accepting booleans or coercion."""
    try:
        return _NONNEGATIVE_INTEGER.validate_python(value)
    except ValidationError as error:
        raise ValueError(f"{name} must be a non-negative integer") from error


def validate_nonnegative_finite_seconds(value: object) -> float:
    """Apply the shared duration constraint, preserving ValidationError details."""
    return _SECONDS.validate_python(value)


def parse_json_object(value: object) -> JSONObject:
    """Parse raw JSON without coercing its root object or scalar values."""
    text = _STRING.validate_python(value)
    return _JSON_OBJECT.validate_python(json.loads(text), strict=True)
