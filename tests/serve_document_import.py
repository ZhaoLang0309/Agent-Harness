"""Start the local importer with a deterministic model that cites actual hits."""

import json
import sys
from unittest.mock import patch

from agent_harness.web.__main__ import main
from agent_harness.web.demo import DemoModel


class DocumentDemo(DemoModel):
    async def _knowledge(self, messages):
        user = next(message for message in reversed(messages) if message["role"] == "user")
        reference = json.loads(json.loads(user["content"])["untrusted_reference_data"])
        if messages[-1]["role"] == "tool" and reference["evidence"]:
            unit = reference["evidence"][0]
            return {"role": "assistant", "content": json.dumps({
                "basis": "knowledge", "status": "answered", "answer": unit["text"],
                "citations": [unit["id"]], "missing_information": [],
            })}
        return await super()._knowledge(messages)


if __name__ == "__main__":
    with patch("agent_harness.web.demo.DemoModel", DocumentDemo):
        raise SystemExit(main(["--demo", *sys.argv[1:]]))
