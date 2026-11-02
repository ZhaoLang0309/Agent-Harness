"""The UI publishes only validated grounded results and persists their envelope."""

import json
import unittest

from agent_harness.rag.retrieval import LocalKnowledge
from agent_harness.web.controller import UIController
from test_async_runtime import response
from test_rag_retrieval import corpus
from test_web_controller import UIControllerFixture


class StructuredUITests(UIControllerFixture, unittest.IsolatedAsyncioTestCase):
    async def make_controller(self):
        controller = UIController(workspace=self.root, data_dir=self.root / "structured",
            model_factory=self.models, registry=self.registry, knowledge=LocalKnowledge(corpus()),
            structured_answers=True, stream=True)
        self.addAsyncCleanup(controller.close)
        return controller

    async def test_validated_answer_survives_restart(self):
        controller = await self.make_controller()
        content = {"status": "answered", "answer": "Use CAS.",
                   "citations": [corpus().evidence[2].id], "missing_information": []}
        reply = response()
        reply.choices[0].message.content = json.dumps(content)
        self.model.generate.side_effect = None
        self.model.generate.return_value = reply
        key = controller.create_session()["id"]
        run = controller.start(key, "aTrust CAS")
        await run.task
        self.assertEqual(run.status, "completed")
        self.assertIn("Use CAS.", run.result.answer)
        self.assertFalse(run.text)
        restored = await self.make_controller()
        turn = restored.session(key)["knowledge_turns"][0]
        self.assertEqual(turn["structured_answer"], content)
        self.assertEqual(turn["retrieval"]["citations"]["cited"], content["citations"])

    async def test_invalid_answer_is_not_displayed_or_saved(self):
        controller = await self.make_controller()
        reply = response()
        reply.choices[0].message.content = json.dumps({"status": "answered", "answer": "Invented secret.",
            "citations": ["Effffffffffffffff"], "missing_information": []})
        self.model.generate.side_effect = None
        self.model.generate.return_value = reply
        key = controller.create_session()["id"]
        run = controller.start(key, "aTrust")
        await run.task
        self.assertEqual(run.status, "error")
        self.assertIsNone(run.result)
        self.assertFalse(run.text)
        self.assertEqual(controller.session(key)["messages"], [])
        self.assertNotIn("Invented secret", str(run.snapshot()))
