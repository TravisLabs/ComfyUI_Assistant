# Bug Fixes (`misc-fixes`)

Summary of bugs fixed on the `misc-fixes` branch, what was changed, and why.

## 0. Default result limits for lookup tools and routes (`b13bac5`)

- **Why:** Tool schemas advertised default limits (`search_docs`: 6, `get_node_docs`: 8, `search_installed_nodes`: 25, `search_memory`: 8, `recall_experience`: 5), but omitted limits fell through to `0` (unlimited). On a 51,136-chunk KB with embeddings enabled, `search_docs` without `limit` returned every chunk (~16.8M tokens) and overflowed the context window. `debug.py` also omitted `config.limits` from diagnostic reports.
- **What:**
  - `routes.py`: Changed omitted/`None` defaults to `6` (`docs_search`), `8` (`docs_node`), and `8` (`memory_search`) while preserving explicit `0`.
  - `web/chatbot.js`: Applied advertised defaults in `searchInstalledNodes` (25), `searchDocs` (6), `getNodeDocs` (8), `searchMemory` (8), and `recallExperience` (5) when `limit` is omitted, `null`, `0`, or negative.
  - `debug.py`: Added `limits` to `_config_summary()`.
  - `tests/test_routes.py`, `tests/test_chatbot.cjs`: Added regression tests.

## 1. `extractInlineActions()` crash on `null` / non-object JSON blocks

- **Why:** When a model returned no native tool calls and its reply contained a fenced JSON block decoding to `null` or containing non-object array elements (e.g. `[null, 123, "str"]`), reading `item.tool` threw a `TypeError` and aborted the reply into an error bubble.
- **What:**
  - `web/chatbot.js`: Added `if (!item || typeof item !== "object") continue;` before accessing `item.tool` / `item.action` / `item.name`.
  - `tests/test_chatbot.cjs`: Added `"extractInlineActions ignores null and non-object JSON entries"`.
