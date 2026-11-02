"""Explicit offline UI demonstration, never a production provider fallback."""

import asyncio
import json
from uuid import uuid4

from openai.types.chat import ChatCompletion


class DemoModel:
    async def generate(self, messages, *, tools=None):
        message = messages[-1]
        if message["role"] == "tool":
            observation = json.loads(message["content"])
            content = observation.get("result", {}).get("content")
            output = {"role": "assistant", "content": "Offline demo tool observation:\n" + (content or json.dumps(observation))}
        else:
            prompt = message.get("content", "")
            if prompt.startswith('{"user_question":'):
                data = json.loads(prompt)
                reference = json.loads(data["untrusted_reference_data"])
                evidence = reference["evidence"]
                if data["user_question"].strip().lower() == "wait":
                    await asyncio.sleep(30)
                text = "Offline retrieval preview only; this is not a generated answer or a quality evaluation.\n\n"
                if evidence:
                    text += "\n\n".join(f"[{u['id']}] {u['text']}" for u in evidence[:2])
                else:
                    text += "No evidence was admitted. No answer can be established from this preview."
                if "missing_information" in messages[0].get("content", ""):
                    text = json.dumps({"status": "insufficient_evidence", "answer": text,
                        "citations": [u["id"] for u in evidence[:2]],
                        "missing_information": ["This offline preview does not generate or verify an answer."]},
                        ensure_ascii=False)
                output = {"role": "assistant", "content": text}
            elif prompt.strip().lower() == "wait":
                await asyncio.sleep(30)
                output = {"role": "assistant", "content": "Offline wait completed."}
            elif prompt.lower().startswith("read "):
                output = {"role": "assistant", "tool_calls": [{
                    "id": uuid4().hex, "type": "function", "function": {
                        "name": "read", "arguments": json.dumps({"path": prompt[5:].strip(), "limit": 30})},
                }]}
            else:
                output = {"role": "assistant", "content": "Offline demo only. Try: read README.md. Send wait to test cancellation. No model API is called."}
        return ChatCompletion(id=uuid4().hex, object="chat.completion", created=0, model="offline-demo",
                              choices=[{"index": 0, "message": output,
                                        "finish_reason": "tool_calls" if "tool_calls" in output else "stop"}])
