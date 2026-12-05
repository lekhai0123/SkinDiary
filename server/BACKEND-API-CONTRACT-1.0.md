# Backend API contract 1.0.0

This contract describes the local Android-facing API. It is not a public deployment contract.

## Connection and versioning

- Backend base URL on the development machine: `http://127.0.0.1:8765`.
- On Android USB testing, use `adb reverse tcp:8765 tcp:8765`; the app connects to its local loopback.
- Every `/api/*` response carries `X-API-Version: 1.0.0`; OpenAPI `info.version` is also `1.0.0`.
- Existing paths stay unprefixed for compatibility with the installed Android client. A future breaking contract change requires a new major version and a migration plan before old routes are removed.
- OpenAPI JSON is served by FastAPI at `/openapi.json`. Every Android-facing route in the table has an explicit Pydantic response model; the central chat, citation, health, catalogue, journal, and report response models are included in OpenAPI. Framework error responses still use FastAPI's standard envelope.

## Android-facing routes

| Method and path | Purpose | Main behavior |
|---|---|---|
| `GET /api/health` | Liveness/readiness | `status=ok` means the API responds. `chat_ready=true` additionally requires a validated active KB, a loaded configured language model, and the retrieval dependencies for the active KB. `not_ready_reason` remains the primary backward-compatible reason; `not_ready_reasons` lists every observed blocker so an unpublished KB does not hide a model or retrieval failure. `model_state=auth_error` and `model_auth_error` distinguish HTTP 401/403 from an unavailable model service; upstream error bodies and credentials are not returned. The endpoint probes metadata only and sends no inference input. |
| `GET /api/kb/version` | Active KB identity | Returns `version`, `ready`, `retrieval`, and `embedding_model`. |
| `GET /api/diseases` | Reviewed disease-card catalogue | Only returns disease classes from a validated active KB. |
| `GET /api/disease/{class_id}` | Reviewed disease-card content | Returns verified chunks and the active KB version; returns 404 when there is no reviewed card. |
| `GET /api/library` | Active source-document catalogue | Groups verified chunks by source document, including RAG documents that have no disease-class assignment. |
| `GET /api/library/{document_id}?offset=0&limit=30` | Read active source document | Returns a paginated slice of verified chunks, source details, and the active KB version; `limit` is capped at 100. |
| `POST /api/chat` | Grounded assistant | Accepts a question and optional context; only retrieved, verified KB chunks may support citations. |
| `GET /api/report/status` | Report candidate status | Separates candidate availability/indexing from QA review; `reviewed` remains false until a supported review gate exists. Unsupported generation modes are reported as not ready. |
| `POST /api/report/chat` | Explicit report preview | Requires `preview_consent=true`; responses are marked preview and `qa_validated=false`. This is not the production knowledge base. |
| `/api/journal` | Device-encrypted journal sync | Requires a per-device Bearer key. The server stores ciphertext, not plaintext observations. |

## Chat request and response

`POST /api/chat` accepts JSON with `question` (1–1,600 characters) and optional `context` (up to 10 items, each up to 500 characters). Context is untrusted conversational data and is not treated as source evidence. Images, forged KB content, and oversized request bodies are rejected. The request body limit is 64 KiB before JSON parsing.

`ChatReply` has these required fields:

- `status`: `answered`, `fallback`, `blocked`, `refused`, or `unavailable`.
- `answer`: user-visible answer text. A supporting quote is followed by its reference marker, such as `[1]`.
- `citations`: source entries with `id`, `title`, `url`, `quote`, `reference`, and optional publisher/year/version/pages/section metadata.
- `footer`: safety guidance.
- `kb_version`: the active KB version used for the answer.

`unavailable` is retryable infrastructure failure; `refused` means valid retrieval produced no sufficient evidence. They must not be collapsed into one state. `fallback` is a source quote returned when optional generation fails; it is not a model-generated synthesis.

## Journal routes

All journal routes require `Authorization: Bearer <device-key>`; the key is hashed before ownership lookup. The encrypted payload is bounded and must pass the expected envelope shape. A device is limited to 250 records; exceeding the limit returns 409. The Android client is responsible for encryption and key retention/recovery.

## HTTP errors and remaining contract work

Input validation returns HTTP 422, oversized request bodies return 413, missing device authorization returns 401, quota conflicts return 409, and missing database configuration returns 503. Handled HTTP, validation, request-size, and unexpected internal 500 responses include `error.code`/`error.message` while preserving the legacy `detail` field. Validation and internal 500 responses omit submitted values and exception text. Physical Android instrumentation remains open.
