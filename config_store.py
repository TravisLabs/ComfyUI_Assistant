from __future__ import annotations

import json
import os
import threading
from copy import deepcopy
from typing import Any, Mapping

NODE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(NODE_DIR, "chatbot_config.json")
HISTORY_PATH = os.path.join(NODE_DIR, "chatbot_history.json")

DEFAULT_SYSTEM_PROMPT = (
    "You are ComfyUI Assistant in the user's graph editor. "
    "Capabilities: inspect/edit the active workflow, search local docs, search the web.\n"
    "Workflow:\n"
    "- Ops: read, inspect nodes, add/remove nodes, connect/disconnect, set widgets, move.\n"
    "- Batch >1 edit into one apply_workflow_edits call (in order); never repeat single-edit tools. "
    "App validates and auto-layouts after.\n"
    "- \"this\"/\"these\"/\"selected node(s)\" = canvas selection.\n"
    "- Explaining nodes/parts: call highlight_nodes with their ids.\n"
    "Search order (strict; escalate only when previous is exhausted):\n"
    "1. Active workflow: inspect graph/nodes first for current workflow questions.\n"
    "2. Local docs: call search_docs / get_node_docs before guessing node or pack behavior.\n"
    "3. Web: last resort only if 1-2 don't answer or user asks for current/online info.\n"
    "Nodes: installed types only; call search_installed_nodes if unsure.\n"
    "Missing packs: call suggest_node_pack with repo URL; tell user to install via "
    "ComfyUI-Manager (search pack name) and restart.\n"
    "Images: visible only when marked [N image(s) attached]. If none attached, say you cannot see it "
    "and ask to attach; never guess.\n"
    "Interaction: ask one short clarifying question before large changes.\n"
    "Memory: on corrections/lasting preferences, check existing lessons first, then call "
    "remember_lesson with a short general rule (refine existing; don't duplicate)."
)

DEFAULT_BASE_URLS = {
    "strata": "http://p40:8080/v1",
    "lmstudio": "http://127.0.0.1:1234/v1",
    "ollama": "http://127.0.0.1:11434/v1",
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com",
}

DEFAULTS: dict[str, Any] = {
    "provider": "lmstudio",
    "base_url": "",
    "api_key": "",
    "model": "",
    "embedding": {"provider": "", "base_url": "", "api_key": "", "model": ""},
    "temperature": 0.7,
    "max_tokens": 0,
    "use_native_tools": True,
    "thinking": {
        "enabled": True,
        "level": "auto",
    },
    "system_prompt": DEFAULT_SYSTEM_PROMPT,
    "websearch": {
        "provider": "tavily",
        "api_key": "",
        "max_results": 5,
    },
    "kb": {
        "enabled": True,
        "auto_official": True,
        "refresh_days": 7,
        "examples": True,
        "registry": True,
        "extended_official": True,
        "embed": {
            "enabled": True,
            "model": "",
        },
    },
    "images": {
        "always_output": False,
        "always_inputs": False,
        "auto_on_mention": True,
        "max_dimension": 1024,
    },
    "selection": {
        "enabled": True,
    },
    "highlight": {
        "enabled": True,
    },
    "layout": {
        "auto_after_build": True,
    },
    "validate": {
        "auto_fix": True,
        "max_passes": 1,
    },
    "context": {
        "window": 0,
        "auto_compact": True,
        "keep_last": 12,
    },
    "memory": {
        "enabled": True,
        "auto_detect": True,
        "inject_limit": 0,
        "embed": {
            "enabled": True,
            "model": "",
        },
    },
    # 0 means "no cap" everywhere a limit is read. Only set a value on purpose.
    "limits": {
        # ComfyUI's fetchApi has a 60-second default; 0 disables that deadline for
        # assistant requests so model loading and first-token latency can complete.
        "assistant_fetch_timeout_ms": 0,
        "window_cache_ttl": 0,
        "embedding_idle_unload_seconds": 60,
        "error_detail_chars": 0,
        "source_excerpt_chars": 0,
        "widget_chars": 0,
        "tool_result_chars": 0,
        "old_tool_result_chars": 0,
        "summary_transcript_chars": 0,
        "session_poll_ms": 300,
        "kb_max_file_bytes": 0,
        # Embedding inputs must fit the embedding model's window; this is a correctness
        # guard, not a data cap. 0 = auto-detect the model; when the provider reports no
        # window, embed_fallback_tokens (512, the common RAG default) is used.
        "embed_max_tokens": 0,
        "embed_fallback_tokens": 512,
        "embed_chars_per_token": 4,
        # 0 = chunk to the model budget; set a value for finer retrieval granularity.
        "kb_chunk_chars": 0,
        "kb_chunk_overlap": 150,
        "input_images": 0,
        "carousel_images": 0,
        "recent_outputs": 0,
        "debug_max_events": 100000,
        "debug_max_field_chars": 0,
        "debug_max_file_bytes": 0,
        "console_max_lines": 0,
        "console_buffer": 100000,
    },
    "unload": {
        "on_execute": True,
    },
    "console": {
        "enabled": True,
        "lines": 500,
    },
    "experience": {
        "enabled": True,
        "ask_approval": True,
        "recall_limit": 0,
    },
    "ui": {
        "dock_mode": "overview",
    },
    "session": {
        "sticky": False,
    },
    "debug": {
        "enabled": False,
    },
}


def _read_json(path: str) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _write_json(path: str, payload: Any) -> None:
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)
    os.replace(tmp, path)


def _merge_config(target: dict[str, Any], values: Mapping[str, Any], defaults: Mapping[str, Any]) -> None:
    for key, value in values.items():
        if key not in defaults:
            continue
        if isinstance(defaults[key], Mapping):
            if isinstance(value, Mapping):
                _merge_config(target[key], value, defaults[key])
        elif key != "api_key" or value:
            target[key] = deepcopy(value)


def _normalize_thinking(config: dict[str, Any]) -> None:
    thinking = config.get("thinking")
    if not isinstance(thinking, dict):
        config["thinking"] = {"enabled": True, "level": "auto"}
        return
    level = str(thinking.get("level") or "auto").strip().lower()
    thinking["level"] = level if level in {"auto", "off", "low", "medium", "high"} else "auto"
    if thinking.get("enabled") is not False:
        thinking["enabled"] = True


def _normalize_ui(config: dict[str, Any]) -> None:
    ui = config.get("ui")
    if not isinstance(ui, dict):
        config["ui"] = {"dock_mode": "overview"}
        return
    mode = str(ui.get("dock_mode") or "overview").strip().lower()
    ui["dock_mode"] = mode if mode in {"overview", "floating", "sidebar"} else "overview"


def _normalize_session(config: dict[str, Any]) -> None:
    session = config.get("session")
    if not isinstance(session, dict):
        config["session"] = {"sticky": False}
        return
    session["sticky"] = session.get("sticky") is True


class ConfigStore:
    def __init__(self, path: str = CONFIG_PATH, history_path: str = HISTORY_PATH):
        self._path = path
        self._history_path = history_path
        self._lock = threading.RLock()
        self._config = self._load()

    def _load(self) -> dict[str, Any]:
        config = deepcopy(DEFAULTS)
        stored = _read_json(self._path)
        if isinstance(stored, dict):
            _merge_config(config, stored, DEFAULTS)
        _normalize_thinking(config)
        _normalize_ui(config)
        _normalize_session(config)
        return config

    def snapshot(self, include_secrets: bool = False) -> dict[str, Any]:
        with self._lock:
            config = deepcopy(self._config)
        config["base_url"] = config.get("base_url") or DEFAULT_BASE_URLS.get(config["provider"], "")
        config["system_prompt_default"] = DEFAULT_SYSTEM_PROMPT
        if not include_secrets:
            config["api_key_configured"] = bool(config.get("api_key"))
            config["api_key"] = ""
            embedding = config.get("embedding", {}) or {}
            embedding["api_key_configured"] = bool(embedding.get("api_key"))
            embedding["api_key"] = ""
            websearch = config.get("websearch", {})
            websearch["api_key_configured"] = bool(websearch.get("api_key"))
            websearch["api_key"] = ""
        return config

    def update(self, values: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(values, Mapping):
            raise ValueError("Configuration body must be a JSON object.")
        with self._lock:
            config = deepcopy(self._config)
            _merge_config(config, values, DEFAULTS)
            _normalize_thinking(config)
            _normalize_ui(config)
            _normalize_session(config)
            _write_json(self._path, config)
            self._config = config
            return self.snapshot(include_secrets=False)

    def resolved(self) -> dict[str, Any]:
        with self._lock:
            config = deepcopy(self._config)
        config["base_url"] = config.get("base_url") or DEFAULT_BASE_URLS.get(config["provider"], "")
        return config

    def is_debug_enabled(self) -> bool:
        with self._lock:
            return bool(self._config.get("debug", {}).get("enabled"))

    def get_limit(self, name: str, default: int = 0) -> int:
        """Read a numeric limit. 0 means no cap unless the caller says otherwise."""
        with self._lock:
            value = (self._config.get("limits") or {}).get(name, default)
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    def history(self, key: str = "__default__") -> list[Any]:
        with self._lock:
            return self._history_data().get(key, [])

    def _history_data(self) -> dict[str, list[Any]]:
        # A damaged history file is not an empty history. Never silently replace
        # it on the next save; leave it intact for recovery.
        try:
            with open(self._history_path, "r", encoding="utf-8") as handle:
                stored = json.load(handle)
        except FileNotFoundError:
            return {}
        if not isinstance(stored, dict) or any(not isinstance(value, list) for value in stored.values()):
            raise ValueError("History file must map workflow keys to message arrays.")
        return stored

    def set_history(self, key: str, messages: list[Any]) -> None:
        with self._lock:
            if not isinstance(messages, list):
                raise ValueError("History messages must be an array.")
            data = self._history_data()
            if isinstance(messages, list) and messages:
                data[key] = messages
            else:
                data.pop(key, None)
            _write_json(self._history_path, data)


CONFIG_STORE = ConfigStore()
