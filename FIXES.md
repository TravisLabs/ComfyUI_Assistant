# Bug Fixes (`misc-fixes`)

Summary of bugs fixed on the `misc-fixes` branch, what was changed, and why.

## 0. Default result limits for lookup tools and routes (`b13bac5`)

- **Why:** Tool schemas advertised default limits (`search_docs`: 6, `get_node_docs`: 8, `search_installed_nodes`: 25, `search_memory`: 8, `recall_experience`: 5), but omitted limits fell through to `0` (unlimited). On a 51,136-chunk KB with embeddings enabled, `search_docs` without `limit` returned every chunk (~16.8M tokens) and overflowed the context window. `debug.py` also omitted `config.limits` from diagnostic reports.
- **What:**
  - `routes.py`: Changed omitted/`None` defaults to `6` (`docs_search`), `8` (`docs_node`), and `8` (`memory_search`) while preserving explicit `0`.
  - `web/chatbot.js`: Applied advertised defaults in `searchInstalledNodes` (25), `searchDocs` (6), `getNodeDocs` (8), `searchMemory` (8), and `recallExperience` (5) when `limit` is omitted, `null`, `0`, or negative.
  - `debug.py`: Added `limits` to `_config_summary()` (reported under `config.flags.limits`).
  - `tests/test_routes.py`, `tests/test_chatbot.cjs`: Added regression tests.

## 1. `extractInlineActions()` crash on `null` / non-object JSON blocks

- **Why:** When a model returned no native tool calls and its reply contained a fenced JSON block decoding to `null` or containing non-object array elements (e.g. `[null, 123, "str"]`), reading `item.tool` threw a `TypeError` and aborted the reply into an error bubble.
- **What:**
  - `web/chatbot.js`: Added `if (!item || typeof item !== "object") continue;` before accessing `item.tool` / `item.action` / `item.name`.
  - `tests/test_chatbot.cjs`: Added `"extractInlineActions ignores null and non-object JSON entries"`.

## 2. Overlapping chat cards overwriting `state.pendingCard`

- **Why:** If a workflow run finished and called `askRunApproval()` while a confirmation card (`remove_node` / `apply_workflow_edits`) was already open, `appendChatCard()` overwrote `state.pendingCard`. Pressing `Escape`, cancelling, or steering only resolved the newest card and left the earlier promise unresolved.
- **What:**
  - `web/chatbot.js`: Tracked open card closers in `state.pendingCards` while keeping `state.pendingCard` pointing at the top card for backwards compatibility (`Escape` pops the top card; `cancelWorkflowTests`, `cancelAgent`, and `injectInstruction` close all open cards). Added a `closed` guard so each card resolves once.
  - `tests/test_chatbot.cjs`: Added `"overlapping chat cards remain dismissible via a stack without leaving promises hanging"`.

## 3. `kb.node_docs()` exceeding requested `limit`

- **Why:** The `source_kind = 'node'` query had no `LIMIT`, and the follow-up `pack` query used `max(1, limit - len(results))`. When node chunks met or exceeded `limit`, `node_docs()` still returned extra node chunks plus at least one pack chunk.
- **What:**
  - `kb.py`: Added `LIMIT ?` to the `source_kind = 'node'` query when `limit` is positive, guarded the `pack` query with `not limit or len(results) < limit`, and replaced `max(1, limit - len(results))` with `limit - len(results)`.
  - `tests/test_storage.py`: Added `test_node_docs_respects_limit`.

## 4. Unhandled `resolve_embedding_model()` errors returning HTTP 500

- **Why:** In `kb_embedding_confirm`, `memory_reindex`, and `experience_reindex`, `providers.resolve_embedding_model()` ran outside `try/except`. When the embedding backend was unreachable or errored, the exception escaped as an HTTP 500 without recording the error.
- **What:**
  - `routes.py`: Caught exceptions from `resolve_embedding_model()` in `kb_embedding_confirm` (returning JSON 502), and moved model resolution inside the existing `try/except` blocks of `memory_reindex` and `experience_reindex` so `set_embed_error()` is called and JSON 502 is returned.
  - `tests/test_routes.py`: Added `test_resolve_embedding_model_errors_return_502`.

## 5. Unlocked file I/O and log rotation race in `debug.py`

- **Why:** `_write_file()` and `clear()`'s file deletions executed outside `_lock`, so concurrent `log()` / `clear()` calls could race during rotation (`os.path.exists` / `os.path.getsize` / `os.remove` / `os.replace`) and silently drop lines or leave inconsistent files.
- **What:**
  - `debug.py`: Moved `_write_file()` in `log()` and log/backup removal in `clear()` inside `_lock`.
  - `tests/test_debug_console.py`: Added `test_concurrent_log_and_rotate_do_not_drop_or_corrupt`.

## 6. `console.recent()` reporting truncated count as `total`

- **Why:** `collected` was sliced to the last `count` entries before `len(collected)` was computed, so callers could never tell how many matching lines existed or whether the response was truncated.
- **What:**
  - `console.py`: Captured `total = len(collected)` before slicing `collected[-count:]`.
  - `tests/test_debug_console.py`: Added `test_recent_reports_total_before_truncation`.

## 7. `populateThinkingLevelMenu()` reading stale `state.config`

- **Why:** Changing `#ccb-provider`, `#ccb-base-url`, or `#ccb-model` in Settings did not update the thinking-level dropdown until **Save**, because `populateThinkingLevelMenu()` read `state.config` instead of the live input values. The `#ccb-base-url` change handler also skipped calling `populateThinkingLevelMenu()`.
- **What:**
  - `web/chatbot.js`: Updated `populateThinkingLevelMenu()` to read `#ccb-provider`, `#ccb-base-url`, and `#ccb-model` from `state.dom.root` when present (falling back to `state.config`), and called it on `#ccb-base-url` changes.
  - `tests/test_chatbot.cjs`: Added `"populateThinkingLevelMenu uses live Settings DOM values before Save"`.

## 8. Uncaught `ValueError`/`TypeError` on `refresh_days` in KB routes

- **Why:** `kb_rebuild` and `kb_sync_official` passed `payload.get("refresh_days", ...)` directly to `int()`, so `null` or non-numeric strings raised an unhandled exception (HTTP 500) instead of returning HTTP 400.
- **What:**
  - `routes.py`: Caught `(TypeError, ValueError)` on `int(...)` in `kb_rebuild` and `kb_sync_official` and returned JSON 400.
  - `tests/test_routes.py`: Added `test_invalid_refresh_days_returns_400`.

## 9. Invalid web search `count` returning HTTP 502 instead of 400

- **Why:** `web_search` passed `payload.get("count")` straight to `websearch.search()`, where `int(count ...)` raised `ValueError` and was caught by `except Exception` as HTTP 502 (Bad Gateway).
- **What:**
  - `routes.py`: Validated non-`None` `count` as an integer before calling `websearch.search()`, returning JSON 400 on `(TypeError, ValueError)`.
  - `tests/test_routes.py`: Added `test_websearch_invalid_count_returns_400`.

## 10. `TypeError` in `providers.context_window()` on non-scalar JSON values

- **Why:** Both the `lmstudio` and `ollama` branches called `int(value)` while only catching `(aiohttp.ClientError, asyncio.TimeoutError, ValueError)`. A `null`, list, or dict JSON value escaped as `TypeError`.
- **What:**
  - `providers.py`: Reused `_positive_int(...)` and included `TypeError` in both exception clauses. In the `ollama` branch, skip non-positive/invalid `*.context_length` entries and continue checking fallback keys.
  - `tests/test_provider_parsing.py`: Added `test_context_window_ignores_non_scalar_json_values`.

## 11. `providers.embed()` marking model as used on failure

- **Why:** In `embed()`, the `except BaseException:` path passed `embedding_used=True` to `_release_model_activity()`. If `_embed_impl()` failed before using the provider (e.g. validation error or unreachable endpoint), the model was added to `_used_embedding_models` and scheduled for background idle unloading even though it had not been used.
- **What:**
  - `providers.py`: Passed `False` to `_release_model_activity()` in the exception branch so the lease is released without marking the model as used (preserving state if a prior call succeeded).
  - `tests/test_provider_parsing.py`: Added `test_embed_failure_does_not_mark_model_used`.

## 12. Ring buffer `maxlen` cached forever in `debug.py` and `console.py`

- **Why:** Both `_buffer()` and `_entries()` only read `limits.debug_max_events` / `limits.console_buffer` on first initialization, so updating those limits at runtime had no effect until restarting ComfyUI.
- **What:**
  - `debug.py`, `console.py`: Checked the configured `maxlen` on each access and rebuilt the `deque` with existing entries preserved whenever the limit changes (`0` → `None` unbounded).
  - `tests/test_debug_console.py`: Added `test_ring_buffers_resize_on_limit_change`.

## 13. `experience.list_experiences(enabled_only=True)` missing `ORDER BY`

- **Why:** `_SELECT_ENABLED` lacked `ORDER BY id DESC`, so `list_experiences(enabled_only=True)` returned rows in arbitrary SQLite scan order instead of matching `list_experiences(enabled_only=False)`.
- **What:**
  - `experience.py`: Appended `ORDER BY id DESC` to `_SELECT_ENABLED`.
  - `tests/test_experience.py`: Added `test_list_experiences_enabled_only_is_ordered_newest_first`.

## 14. `asyncio.run()` inside sync helpers in `kb.py`

- **Why:** `_effective_chunk_chars`, `_resolve_embed_model`, `index_embeddings`, and `_vector_search` called `asyncio.run()` directly, which raises `RuntimeError` if invoked from a thread with a running event loop.
- **What:**
  - `kb.py`: Added `_run_async(coro)` which runs `asyncio.run(coro)` directly when no loop is running, or on a daemon helper thread (propagating exceptions) when a loop is already running; updated all 6 call sites to use `_run_async()`.
  - `tests/test_kb_embeddings.py`: Added `test_run_async_works_inside_running_event_loop`.

## 15. Fractional and `Infinity` limits bypassing defaults in JS tool wrappers

- **Why:** Checking `Number(limit) > 0 ? Math.floor(Number(limit)) : <default>` allowed `0 < limit < 1` (e.g. `0.5`) to floor to `0` (forwarded as unlimited to `routes.py`, or returning 1 result in `searchInstalledNodes`) and allowed `Infinity` to serialize to `null` (defaulting to `0` in `experience_relevant`).
- **What:**
  - `web/chatbot.js`: Floored first and checked `Number.isFinite(parsedLimit) && parsedLimit > 0` in `searchInstalledNodes`, `searchDocs`, `getNodeDocs`, `searchMemory`, and `recallExperience`.
  - `tests/test_chatbot.cjs`: Extended `"lookup tool wrappers apply advertised defaults when limit is omitted, null, or 0"` with `0.5`, `0.9`, `0.2`, and `Infinity`.

## 16. Edge cases in `providers.context_window()` and `_positive_int()`

- **Why:**
  - Ollama called `(info or {}).items()` before checking `isinstance(info, Mapping)`, raising `AttributeError` on truthy non-mapping `model_info`.
  - LM Studio's `loaded_context_length or max_context_length` short-circuited on a truthy invalid `loaded_context_length`, dropping a valid `max_context_length`.
  - `_positive_int(True)` returned `1` because `bool` subclasses `int`.
- **What:**
  - `providers.py`: Rejected `bool` in `_positive_int()`, checked `_positive_int(loaded_context_length) or _positive_int(max_context_length) or None` for LM Studio, and guarded the Ollama `model_info` loop with `isinstance(info, Mapping)`.
  - `tests/test_provider_parsing.py`: Extended `test_context_window_ignores_non_scalar_json_values`.

## 17. `refreshModels()` leaving `#ccb-thinking-level` stale

- **Why:** After switching `#ccb-provider` or `#ccb-base-url`, `refreshModels()` updated `#ccb-model` programmatically via `setModelOptions()` (no DOM `change` event) without re-running `populateThinkingLevelMenu()`, so the menu stayed stuck on `["auto"]` until the user manually changed the model or clicked Save.
- **What:**
  - `web/chatbot.js`: Called `populateThinkingLevelMenu()` immediately after `setModelOptions()` in `refreshModels()`.
  - `tests/test_chatbot.cjs`: Added `"refreshModels updates thinking-level menu after setting model options"`.

## 18. Uncaught `refresh_days` conversion error in `kb_start`

- **Why:** `kb_start` called `int(config.get("refresh_days", 7))` without error handling, returning HTTP 500 if `kb.refresh_days` in saved config was `null` or non-numeric.
- **What:**
  - `routes.py`: Guarded `kb_start` against `bool`, `float`, `TypeError`, and `ValueError`, falling back to the default `7` days so startup indexing is not blocked by malformed saved config.
  - `tests/test_routes.py`: Extended `test_kb_starts_lazily_only_when_enabled`.

## 19. Reject `bool` and `float` for `count` and `refresh_days`

- **Why:** Python's `int()` accepts `bool` (`True`/`False` → `1`/`0`) and silently truncates `float` (`3.9` → `3`), allowing non-integer inputs past validation on `web_search`, `kb_rebuild`, and `kb_sync_official`. (`count: null` stays treated as omitted for compatibility with tool callers that send `null` for optional fields.)
- **What:**
  - `routes.py`: Rejected `isinstance(..., (bool, float))` with HTTP 400 in `web_search`, `kb_rebuild`, and `kb_sync_official`.
  - `tests/test_routes.py`: Extended `test_invalid_refresh_days_returns_400` and `test_websearch_invalid_count_returns_400`.

## 20. Test integrity check and `FIXES.md` path accuracy

- **Why:** `FIXES.md` did not specify that `_config_summary()` nests `limits` under `config.flags.limits`, and `test_concurrent_log_and_rotate_do_not_drop_or_corrupt` only checked file existence rather than verifying written JSON lines.
- **What:**
  - `FIXES.md`: Clarified `config.flags.limits` under item 0.
  - `tests/test_debug_console.py`: Parsed every line across `debug.log.1` and `debug.log` as valid JSON in `test_concurrent_log_and_rotate_do_not_drop_or_corrupt`.

## 21. Prevent recursive `compaction_archive` nesting

- **Why:** `historyMessageSnapshot()` copied `compaction_archive` recursively and `compactContext()` snapshotted all of `state.messages`, including any prior summary's `compaction_archive`. Repeated compactions nested archives inside archives, bloating `chatbot_history.json` and memory exponentially.
- **What:**
  - `web/chatbot.js`: Updated `historyMessageSnapshot(message, options)` (preserving `Array.prototype.map` compatibility when `options` is a numeric index) to omit nested archives when `options?.includeArchive === false`. Both recursive archive snapshots and `compactContext()` now keep only a single archive level.
  - `tests/test_chatbot.cjs`: Added `"repeated compaction does not nest compaction_archive recursively"`.

## 22. Run `prepareContext()` between tool-loop iterations in `runAgent()`

- **Why:** `prepareContext()` only ran once per user message in `submitInput()`, so multi-step tool loops could accumulate large tool results and exceed the context window mid-turn even with `auto_compact` enabled.
- **What:**
  - `web/chatbot.js`: Called `prepareContext()` before every follow-up iteration in `runAgent()` (guarded with `typeof prepareContext === "function"` and followed by a cancellation/`runId` check).
  - `tests/test_chatbot.cjs`: Added `"runAgent calls prepareContext before subsequent tool-loop turns"`.

## 23. Handle `null` / non-integer `index` in OpenAI streaming `delta.tool_calls`

- **Why:** `call.get("index", 0)` returned `None` when a chunk explicitly sent `"index": null`, causing `sorted(pending)` to raise `TypeError` when mixed with integer keys.
- **What:**
  - `providers.py`: Normalized `call.get("index")` to an `int`, falling back to `0` for `None`, `bool`, or unparseable values.
  - `tests/test_provider_parsing.py`: Added `test_openai_tool_call_null_index_defaults_to_zero`.

## 24. Handle non-string `function.arguments` in `_anthropic_messages`

- **Why:** `json.loads(function.get("arguments") or "{}")` only caught `json.JSONDecodeError`, so an already-parsed `dict` or non-string value raised an uncaught `TypeError`.
- **What:**
  - `providers.py`: Accepted `Mapping` values directly, parsed JSON strings (requiring a `dict`), and fell back to `{}` for other types or invalid JSON.
  - `tests/test_provider_parsing.py`: Added `test_anthropic_messages_handles_non_string_tool_arguments`.

## 25. Respect `limits.tool_result_chars` for `get_node_docs` supplementary fields

- **Why:** `recordToolResult()` hardcoded `maxLength = 0` for `get_node_docs` so `result.node` would not be truncated, which also prevented `limits.tool_result_chars` from trimming oversized `results` and `examples` arrays.
- **What:**
  - `web/chatbot.js`: When `limits.tool_result_chars` is positive and a `get_node_docs` payload exceeds it, preserved `result.node` and metadata intact while popping trailing entries from `results` and `examples` until within budget (setting `truncated: true` if any were dropped). Guarded `limitSetting` with `typeof limitSetting === "function"` for isolated test contexts.
  - `tests/test_chatbot.cjs`: Added `"recordToolResult trims get_node_docs supplementary arrays under tool_result_chars while preserving node"`.

## 26. Slice relative to `archiveIndex` in `restorePreviousChat()`

- **Why:** `compactArchiveMessage()` scans `state.messages` from the end, but `restorePreviousChat()` hardcoded `state.messages.slice(1 + retainedTail)`, dropping or duplicating messages if the archive message was at an index greater than `0`.
- **What:**
  - `web/chatbot.js`: Computed `archiveIndex = state.messages.indexOf(archive)`, preserved `state.messages.slice(0, archiveIndex)`, and sliced after `archiveIndex + 1 + retainedTail`.
  - `tests/test_chatbot.cjs`: Added `"restorePreviousChat slices relative to archive index when archive is not at index 0"`.

## 27. Evict `_idle_configs` entries after idle unload

- **Why:** After `_timer_unload()` completed, it discarded `key` from `_used_embedding_models` but left `_idle_configs[key]` (holding a copied `config` dict, including `api_key`) in memory indefinitely.
- **What:**
  - `providers.py`: Popped `_idle_configs[key]` inside `_activity_condition` when `generation` still matches and the model has no active leases.
  - `tests/test_provider_parsing.py`: Added `test_idle_unload_evicts_idle_config`.
