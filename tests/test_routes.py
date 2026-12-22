"""Run route validation without importing/starting the ComfyUI server."""

import ast
import importlib.util
import json
import sys
import types
import unittest
from pathlib import Path
from typing import Any, Mapping
from unittest.mock import AsyncMock, Mock, patch

from aiohttp import web

NODE_DIR = Path(__file__).resolve().parents[1]


def _load_routes_module():
    package_name = "assistant_routes_under_test"
    package = types.ModuleType(package_name)
    package.__path__ = [str(NODE_DIR)]
    sys.modules[package_name] = package

    server = types.ModuleType("server")
    server.PromptServer = types.SimpleNamespace(
        instance=types.SimpleNamespace(routes=web.RouteTableDef())
    )
    sys.modules["server"] = server

    spec = importlib.util.spec_from_file_location(f"{package_name}.routes", str(NODE_DIR / "routes.py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class RouteValidationTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.routes_module = _load_routes_module()
        self.config = Mock()
        self.routes_module.CONFIG_STORE = self.config
        tree = ast.parse((NODE_DIR / "routes.py").read_text(encoding="utf-8"))
        self.body_handlers = [
            node.name
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name != "_json_object"
            and any(isinstance(call, ast.Name) and call.id == "_json_object" for call in ast.walk(node))
        ]

    def handler(self, name):
        return getattr(self.routes_module, name)

    async def test_non_object_bodies_rejected_by_all_json_routes(self):
        for name in self.body_handlers:
            for payload in (None, [], "text", 1):
                with self.subTest(route=name, payload=payload):
                    request = Mock(json=AsyncMock(return_value=payload))
                    with self.assertRaises(web.HTTPBadRequest) as error:
                        await self.handler(name)(request)
                    self.assertEqual(json.loads(error.exception.text)["error"], "JSON body must be an object.")
        self.config.set_history.assert_not_called()

    async def test_invalid_history_cannot_delete_saved_conversation(self):
        request = Mock(json=AsyncMock(return_value={"messages": None}))
        response = await self.handler("set_history")(request)
        self.assertEqual(response.status, 400)
        self.config.set_history.assert_not_called()

    async def test_chat_validates_collections_before_opening_stream(self):
        for payload in ({"messages": None}, {"messages": ["bad"]}, {"tools": {}}, {"tools": [None]}):
            with self.subTest(payload=payload):
                response = await self.handler("chat")(Mock(json=AsyncMock(return_value=payload)))
                self.assertEqual(response.status, 400)
        self.config.resolved.assert_not_called()

    def test_chat_request_thinking_selection_overrides_only_thinking_fields(self):
        self.config.resolved.return_value = {"provider": "strata", "thinking": {"enabled": False, "level": "auto"},
                                             "temperature": 0.2}
        config = self.routes_module._effective_config({"thinking": {"level": "low"}})
        self.assertEqual(config["thinking"], {"enabled": False, "level": "low"})
        self.assertEqual(config["temperature"], 0.2)

    async def test_kb_starts_lazily_only_when_enabled(self):
        request = Mock()
        self.config.resolved.return_value = {"kb": {"enabled": False}}
        with patch.object(self.routes_module.kb, "start_background") as start:
            response = await self.handler("kb_start")(request)
        self.assertFalse(json.loads(response.text)["started"])
        start.assert_not_called()

        self.config.resolved.return_value = {"kb": {"enabled": True, "auto_official": False, "refresh_days": 3}}
        with patch.object(self.routes_module.kb, "start_background") as start:
            response = await self.handler("kb_start")(request)
        self.assertTrue(json.loads(response.text)["started"])
        start.assert_called_once_with(auto_official=False, refresh_days=3)

        self.config.resolved.return_value = {"kb": {"enabled": True, "auto_official": True, "refresh_days": "bad"}}
        with patch.object(self.routes_module.kb, "start_background") as start:
            response = await self.handler("kb_start")(request)
        self.assertTrue(json.loads(response.text)["started"])
        start.assert_called_once_with(auto_official=True, refresh_days=7)

    async def test_experience_record_scrubs_and_stores(self):
        self.config.resolved.return_value = {}
        with patch.object(self.routes_module.experience, "add_experience",
                          return_value={"id": 3, "kind": "failure", "failure_kind": "oom"}) as add, \
                patch.object(self.routes_module, "_experience_vector", new=AsyncMock(return_value=None)):
            request = Mock(json=AsyncMock(return_value={"kind": "failure", "error": "boom sk-abcdef123456"}))
            response = await self.handler("experience_record")(request)
        self.assertEqual(response.status, 200)
        self.assertEqual(json.loads(response.text)["result"]["id"], 3)
        stored = add.call_args.args[0]
        self.assertNotIn("sk-abcdef123456", stored["error"])

    async def test_memory_add_surfaces_merge_result(self):
        self.config.resolved.return_value = {}
        merged = {"id": 7, "updated": True, "merged": True, "similarity": 0.8}
        with patch.object(self.routes_module, "_lesson_vector", new=AsyncMock(return_value=None)), \
                patch.object(self.routes_module.memory, "add_lesson", return_value=merged), \
                patch.object(self.routes_module.memory, "list_lessons", return_value=[]):
            request = Mock(json=AsyncMock(return_value={"action": "add", "text": "a rule"}))
            response = await self.handler("memory_update")(request)
        self.assertEqual(response.status, 200)
        self.assertTrue(json.loads(response.text)["result"]["merged"])

    async def test_search_routes_apply_default_limits_and_preserve_explicit_zero(self):
        self.config.resolved.return_value = {}
        with patch.object(self.routes_module.kb, "search", return_value=[]) as kb_search:
            await self.handler("docs_search")(Mock(json=AsyncMock(return_value={"query": "flux"})))
            await self.handler("docs_search")(Mock(json=AsyncMock(return_value={"query": "flux", "limit": None})))
            await self.handler("docs_search")(Mock(json=AsyncMock(return_value={"query": "flux", "limit": 0})))
        self.assertEqual([call.args[1] for call in kb_search.call_args_list], [6, 6, 0])

        with patch.object(self.routes_module.kb, "node_docs", return_value={}) as node_docs:
            await self.handler("docs_node")(Mock(json=AsyncMock(return_value={"type": "KSampler"})))
            await self.handler("docs_node")(Mock(json=AsyncMock(return_value={"type": "KSampler", "limit": None})))
            await self.handler("docs_node")(Mock(json=AsyncMock(return_value={"type": "KSampler", "limit": 0})))
        self.assertEqual([call.args[1] for call in node_docs.call_args_list], [8, 8, 0])

        with patch.object(self.routes_module, "_lesson_vector", new=AsyncMock(return_value=None)), \
                patch.object(self.routes_module.memory, "search", return_value=[]) as mem_search:
            await self.handler("memory_search")(Mock(json=AsyncMock(return_value={"query": "vae"})))
            await self.handler("memory_search")(Mock(json=AsyncMock(return_value={"query": "vae", "limit": None})))
            await self.handler("memory_search")(Mock(json=AsyncMock(return_value={"query": "vae", "limit": 0})))
        self.assertEqual([call.args[1] for call in mem_search.call_args_list], [8, 8, 0])

        with patch.object(self.routes_module, "_lesson_vector", new=AsyncMock(return_value=None)), \
                patch.object(self.routes_module.memory, "relevant", return_value=[]) as mem_rel:
            await self.handler("memory_relevant")(Mock(json=AsyncMock(return_value={"query": "vae"})))
        self.assertEqual(mem_rel.call_args.args[1], 0)

        with patch.object(self.routes_module, "_experience_vector", new=AsyncMock(return_value=None)), \
                patch.object(self.routes_module.experience, "relevant", return_value=[]) as exp_rel:
            await self.handler("experience_relevant")(Mock(json=AsyncMock(return_value={"task": "img2img"})))
        self.assertEqual(exp_rel.call_args.args[1], 0)

    async def test_resolve_embedding_model_errors_return_502(self):
        self.config.resolved.return_value = {"memory": {"enabled": True, "embed": {"enabled": True, "model": ""}}}
        with patch.object(self.routes_module.providers, "embedding_connection", return_value={}), \
                patch.object(self.routes_module.providers, "resolve_embedding_model",
                             new=AsyncMock(side_effect=RuntimeError("provider down"))), \
                patch.object(self.routes_module.memory, "set_embed_error") as mem_err, \
                patch.object(self.routes_module.memory, "vector_stats", return_value={}), \
                patch.object(self.routes_module.experience, "set_embed_error") as exp_err, \
                patch.object(self.routes_module.experience, "vector_stats", return_value={}), \
                patch.object(self.routes_module.kb, "_embed_settings", return_value=({}, "")):
            r_mem = await self.handler("memory_reindex")(Mock())
            r_exp = await self.handler("experience_reindex")(Mock())
            r_kb = await self.handler("kb_embedding_confirm")(Mock(json=AsyncMock(return_value={
                "action": "reuse", "previous_identity": "a", "current_identity": "b",
            })))
        self.assertEqual(r_mem.status, 502)
        self.assertEqual(r_exp.status, 502)
        self.assertEqual(r_kb.status, 502)
        mem_err.assert_called_once_with("provider down")
        exp_err.assert_called_once_with("provider down")

    async def test_invalid_refresh_days_returns_400(self):
        self.config.resolved.return_value = {"kb": {"refresh_days": 7}}
        for value in (None, "abc", True, False, 3.5):
            with patch.object(self.routes_module.kb, "start_background") as start:
                r_rebuild = await self.handler("kb_rebuild")(Mock(json=AsyncMock(return_value={"refresh_days": value})))
                r_sync = await self.handler("kb_sync_official")(Mock(json=AsyncMock(return_value={"refresh_days": value})))
            self.assertEqual(r_rebuild.status, 400)
            self.assertEqual(r_sync.status, 400)
            start.assert_not_called()

    async def test_websearch_invalid_count_returns_400(self):
        for value in ("abc", True, False, 3.9):
            with patch.object(self.routes_module.websearch, "search", new=AsyncMock()) as search:
                response = await self.handler("web_search")(Mock(json=AsyncMock(return_value={"query": "q", "count": value})))
            self.assertEqual(response.status, 400)
            search.assert_not_called()
