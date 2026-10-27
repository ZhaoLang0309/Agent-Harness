import importlib
import pkgutil
import inspect
from threading import Event
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from openai.types.chat import ChatCompletionToolParam
from pydantic import ConfigDict

from agent_harness.schema import JSONObject, ToolOutput
from agent_harness.validation import StrictModel, require_nonblank_string

type SyncToolHandler = Callable[..., ToolOutput]
type AsyncToolHandler = Callable[..., Coroutine[Any, Any, ToolOutput]]
type ToolHandler = SyncToolHandler | AsyncToolHandler


class ToolArguments(StrictModel):
    """Base contract for validated tool inputs."""

    model_config = ConfigDict(
        validate_default=True,
    )

@dataclass(frozen=True)
class ToolContext:

    workspace: Path
    cancel_event: Event | None = None

    def __post_init__(self) -> None:
        workspace = self.workspace.resolve(strict=True)
        if not self.workspace.is_dir():
            raise ValueError("workspace must be a directory.")

        object.__setattr__(self, "workspace", workspace)

@dataclass(frozen=True)
class ToolDefinition:

    name: str
    description: str
    arguments_model: type[ToolArguments]
    handler: ToolHandler
    retry_safe: bool = False

    def __post_init__(self) -> None:
        require_nonblank_string(self.name, name="Tool name")
        require_nonblank_string(self.description, name="Tool description")
        if not isinstance(self.arguments_model, type) or not issubclass(self.arguments_model, ToolArguments):
            raise TypeError("arguments_model must be a ToolArguments subclass.")
        if not callable(self.handler):
            raise TypeError("Tool handler must be callable.")
        if type(self.retry_safe) is not bool:
            raise TypeError("retry_safe must be a bool.")

    @property
    def is_async(self) -> bool:
        return inspect.iscoroutinefunction(self.handler) or inspect.iscoroutinefunction(
            getattr(self.handler, "__call__", None)
        )

    @property
    def parameters(self) -> JSONObject:
        return cast(JSONObject, self.arguments_model.model_json_schema())

    def to_api_tool(self) -> ChatCompletionToolParam:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

class ToolRegistry:
    def __init__(self) -> None:
        self._definitions: dict[str, ToolDefinition] = {}

    def register(
            self,
            *,
            name: str,
            description: str,
            arguments_model: type[ToolArguments],
            retry_safe: bool = False,
    ) -> Callable[[ToolHandler], ToolHandler]:
        name = require_nonblank_string(name, name="Tool name")
        description = require_nonblank_string(description, name="Tool description")
        if type(retry_safe) is not bool:
            raise TypeError("retry_safe must be a bool.")
        if not isinstance(arguments_model, type) or not issubclass(arguments_model, ToolArguments):
            raise TypeError("arguments_model must be a ToolArguments subclass.")

        def decorator(handler: ToolHandler) -> ToolHandler:
            if name in self._definitions:
                raise ValueError(f"Tool already registered: {name}")

            self._definitions[name] = ToolDefinition(
                name=name,
                description=description,
                arguments_model=arguments_model,
                handler=handler,
                retry_safe=retry_safe,
            )
            return handler

        return decorator

    def get(self, name: str) -> ToolDefinition:
        return self._definitions[name]

    def snapshot(self) -> "ToolRegistry":
        """Copy registration structure; immutable definitions retain their handlers."""
        snapshot = ToolRegistry()
        snapshot._definitions = self._definitions.copy()
        return snapshot

    def api_tools(self) -> list[ChatCompletionToolParam]:
        return [
            definition.to_api_tool()
            for definition in self._definitions.values()
        ]

    def select(self, names: list[str]) -> "ToolRegistry":
        selected = ToolRegistry()
        for name in names:
            name = require_nonblank_string(name, name="Tool name")
            try:
                definition = self.get(name=name)
            except KeyError as error:
                raise ValueError(f"Unknown tool: {name}") from error
            if name in selected._definitions:
                raise ValueError(f"Tool already registered: {name}")
            selected._definitions[name] = definition
        return selected
            

registry = ToolRegistry()

def discover_tools(package_name: str = "agent_harness.tools") -> None:
    package = importlib.import_module(package_name)
    package_path = getattr(package, "__path__", None)

    if package_path is None:
        raise ValueError(f"{package_name!r} must be a Python package.")

    module_names = sorted(
        module.name
        for module in pkgutil.iter_modules(
            package_path,
            prefix=f"{package.__name__}."
        )
        if not module.name.rsplit(".", 1)[-1].startswith("_")
    )

    for module_name in module_names:
        importlib.import_module(module_name)
