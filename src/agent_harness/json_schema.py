"""Adapt a remote JSON Schema to the existing ToolArguments validation contract."""

from copy import deepcopy
import json

from jsonschema import validators
from jsonschema.exceptions import SchemaError, ValidationError
from pydantic import ConfigDict, model_validator
from referencing import Registry
from referencing.exceptions import NoSuchResource, Unresolvable

from agent_harness.schema import JSONObject
from agent_harness.tool_registry import ToolArguments


def _reject_reference(uri: str):
    raise NoSuchResource(ref=uri)


def json_schema_arguments(schema: JSONObject) -> type[ToolArguments]:
    """Validate without coercion; support local refs but never fetch remote refs."""
    snapshot = deepcopy(schema)
    json.dumps(snapshot, allow_nan=False)
    if snapshot.get("type") != "object":
        raise ValueError("Tool input schema must declare type=object.")
    try:
        validator_type = validators.validator_for(snapshot, default=None) if "$schema" in snapshot else validators.Draft202012Validator
        if validator_type is None:
            raise ValueError("Unsupported tool input schema dialect.")
        validator_type.check_schema(snapshot)
    except SchemaError as error:
        raise ValueError("Invalid tool input schema.") from error
    validator = validator_type(snapshot, registry=Registry(retrieve=_reject_reference))

    class SchemaArguments(ToolArguments):
        model_config = ConfigDict(extra="allow", strict=True)

        @model_validator(mode="before")
        @classmethod
        def validate_schema(cls, value):
            json.dumps(value, allow_nan=False)
            try:
                validator.validate(value)
            except ValidationError as error:
                raise ValueError("Arguments do not match the tool input schema.") from error
            except Unresolvable as error:
                raise ValueError("Tool input schema reference could not be resolved locally.") from error
            return value

        @classmethod
        def model_json_schema(cls, *args, **kwargs):
            return deepcopy(snapshot)

    return SchemaArguments
