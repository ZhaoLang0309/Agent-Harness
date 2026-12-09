"""Launch the actual model setup UI with a scripted provider for Chrome checks."""

import os
from pathlib import Path
from unittest.mock import patch

from agent_harness.web.__main__ import main
from test_stream_assembly import chunk
from test_stream_runtime import FakeStreamingModel


class OfflineProvider(FakeStreamingModel):
    def __init__(self, *, api_key, model, json_output):
        if api_key != os.environ["ONBOARDING_EXPECTED_KEY"] or model != "deepseek-flash" or json_output:
            raise ValueError("Unexpected local model settings.")
        with Path(os.environ["ONBOARDING_MODEL_CALLS"]).open("a", encoding="utf-8") as calls:
            calls.write("constructed\n")
        super().__init__([chunk({"content": "Hello from the offline model."}), chunk(finish="stop")])

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc):
        return False


if __name__ == "__main__":
    with patch("agent_harness.providers.async_deepseek.AsyncDeepSeekModel", OfflineProvider):
        raise SystemExit(main())
