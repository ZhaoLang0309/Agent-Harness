"""Completed-conversation ownership shared by both interactive CLI drivers."""

import sys
from pathlib import Path

from agent_harness.run_state import AgentRun
from agent_harness.session import load_session, save_session


class ConversationSession:
    """Own previous completed history; save successfully before replacing it."""

    def __init__(self, *, system_prompt: str, path: Path | None = None) -> None:
        self.path = path
        self.previous_run: AgentRun | None = None
        if path is not None:
            try:
                self.previous_run = load_session(path=path)
            except FileNotFoundError:
                pass
            else:
                if self.previous_run.messages[0]["content"] != system_prompt:
                    raise ValueError("Session system_prompt does not match.")
                print("Session loaded.", file=sys.stderr)

    def reset(self) -> None:
        if self.path is not None:
            self.path.unlink(missing_ok=True)
        self.previous_run = None
        print("Conversation reset.", file=sys.stderr)

    def accept(self, result: AgentRun) -> None:
        if result.termination_reason != "completed":
            return
        if self.path is not None:
            save_session(path=self.path, run=result)
        self.previous_run = result
