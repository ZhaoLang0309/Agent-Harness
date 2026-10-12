import json
from typing import Annotated

from pydantic import AfterValidator, Field, StrictStr, TypeAdapter, ValidationError

from agent_harness.schema import JSONValue


def _require_nonblank(value: str) -> str:
    if not value.strip():
        raise ValueError("Value must be a nonblank string.")
    return value


PositiveInteger = Annotated[int, Field(strict=True, gt=0)]
NonblankString = Annotated[
    str,
    Field(strict=True, min_length=1),
    AfterValidator(_require_nonblank),
]

_NONBLANK_STRING = TypeAdapter(NonblankString)
_POSITIVE_INTEGER = TypeAdapter(PositiveInteger)
_STRING = TypeAdapter(StrictStr)
_JSON_OBJECT = TypeAdapter(dict[str, JSONValue])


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


def parse_json_object(value: object) -> dict[str, JSONValue]:
    """Parse raw JSON without coercing its root object or scalar values."""
    text = _STRING.validate_python(value)
    return _JSON_OBJECT.validate_python(json.loads(text), strict=True)
