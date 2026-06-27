# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
uv sync                                    # install deps (incl. dev group)
uv run pytest -v                           # full test suite
uv run pytest tests/test_pipeline.py -v    # single file
uv run pytest -k chunk_text                # single test by name
uv run python -m karakeep_tts.main         # run the loop locally (needs .env)
docker compose up -d --build               # run as the long-lived daemon
```

`pytest` config lives in `pyproject.toml`; tests use `responses` to mock HTTP and never hit real APIs. There is no linter configured.

## Architecture

A single long-running daemon (`main.py`) that polls a Karakeep bookmark list, narrates each bookmark with OpenAI TTS, uploads the MP3 to Overcast, then deletes the bookmark. One infinite loop: fetch → per-bookmark pipeline → healthcheck ping → `sleep(SLEEP_INTERVAL)`.

Module responsibilities:
- `config.py` — frozen `Config` dataclass; `Config.from_env()` is the only env-var reader (fails fast if `REQUIRED` vars are missing).
- `karakeep.py` — `KarakeepClient` (list-id caching, `includeContent=true` required since Karakeep 0.30.0) and the `Bookmark` value object. **`Bookmark.from_api` returns `None` to mean "skip this bookmark"** (uncrawled link, empty text, unsupported asset/PDF type) — callers filter `None`. This is the main filtering point; branching is on `content.type` (`link` → html2text, `text` → raw).
- `pipeline.py` — `process_bookmark`, the per-bookmark orchestration.
- `tts.py` — text chunking, OpenAI calls, `ffmpeg` concat, ID3 tagging. Pure functions, no Karakeep/Overcast knowledge.
- `overcast.py` — thin wrapper over the external `overcast-uploader` git dependency.
- `telemetry.py` — OpenTelemetry span + counter (see below).

### Idempotency (the load-bearing invariant)

The pipeline is crash-safe via two sidecar files per bookmark in `media_path`: `<title>.mp3` and `<title>.uploaded`. Ordering matters and must be preserved when editing `process_bookmark`:

1. Both files exist → skip straight to Karakeep delete.
2. MP3 exists but no marker → skip TTS, retry upload only.
3. Marker is written **only after** a successful Overcast upload; Karakeep delete happens **last**.

A failure before upload raises without deleting from Karakeep, so the next loop retries. Don't reorder these steps or move the marker write earlier.

### Telemetry

`telemetry.py` calls `get_tracer`/`get_meter` at import time. These are **no-ops unless the process is launched via `opentelemetry-instrument`** (the Docker `ENTRYPOINT`), which installs the real OTLP providers from `OTEL_*` env vars. So local `python -m` runs and tests emit nothing and need no config. Telemetry is off by default even in Docker (`OTEL_SDK_DISABLED=true`); enabling it is purely env-var driven — no code change needed.

Both HTTP clients in use are auto-traced: `requests` (Karakeep/Overcast/healthcheck) and `httpx` (OpenAI SDK), via the respective `opentelemetry-instrumentation-*` packages, which `opentelemetry-instrument` discovers by entry point — no wiring code.

## Gotchas

- `MEDIA_PATH` is intentionally unset in `example.env` — the Dockerfile sets it to `/data/media`; setting it via env_file would override that with an unwritable relative path. See the comment in `example.env`.
- `uv.lock` is frozen in the Docker build (`uv sync --frozen`); add deps with `uv add` so the lock stays in sync.
- `ffmpeg` is a runtime system dependency (installed in the Dockerfile, must be on PATH for local runs).
