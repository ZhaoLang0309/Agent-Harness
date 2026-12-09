"""The live knowledge entry point requests JSON without opening a provider."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, Mock, patch

from agent_harness.web.__main__ import main


class WebModelOptionsTests(unittest.IsolatedAsyncioTestCase):
    def test_full_rag_defaults_to_prepared_bge_model(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            args = ["--demo", "--workspace", directory, "--knowledge",
                    str(root / "manifest.json"), "--rag-models", directory]
            with (
                patch("agent_harness.web.__main__.platform.system", return_value="Darwin"),
                patch("agent_harness.web.__main__.platform.machine", return_value="arm64"),
                patch("agent_harness.web.__main__.which", return_value="/bin/llama-server"),
                patch("agent_harness.tool_registry.discover_tools"),
                patch("agent_harness.web.__main__.serve", side_effect=lambda parsed, *rest: parsed),
            ):
                default = main(args)
                mlx = main(args + ["--reranker", "mlx"])
            self.assertEqual(default.reranker, "bge")
            self.assertEqual(default.bge_model, root / "bge-reranker-v2-m3-Q4_K_M.gguf")
            self.assertEqual(mlx.reranker, "mlx")
            self.assertIsNone(mlx.bge_model)

    async def test_json_mode_is_enabled_only_for_knowledge_conversations(self):
        with TemporaryDirectory() as directory:
            for knowledge in (False, True):
                with self.subTest(knowledge=knowledge):
                    model = Mock(__aenter__=AsyncMock(), __aexit__=AsyncMock(return_value=False))
                    args = ["--workspace", directory]
                    if knowledge:
                        args += ["--knowledge", str(Path(directory) / "manifest.json")]
                    with (
                        patch.dict(os.environ, {"DEEPSEEK_API_KEY": "offline-test-key", "DEEPSEEK_MODEL": "test-model"}),
                        patch("agent_harness.providers.async_deepseek.AsyncDeepSeekModel", return_value=model) as factory,
                        patch("agent_harness.tool_registry.discover_tools"),
                        patch("agent_harness.web.__main__.serve",
                              side_effect=lambda args, workspace, models, *rest: models),
                    ):
                        models = main(args)
                        async with models():
                            pass
                    factory.assert_called_once_with(api_key="offline-test-key",
                                                    model="test-model",
                                                    json_output=knowledge)
