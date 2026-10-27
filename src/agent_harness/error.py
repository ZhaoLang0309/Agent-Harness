class WorkspaceConflictError(OSError):
    """The workspace file no longer matches the expected snapshot."""


class ToolExecutionError(Exception):
    """Expected tool failure with a safe, model-visible code and message."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
