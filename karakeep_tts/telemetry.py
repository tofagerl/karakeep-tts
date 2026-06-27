"""Per-bookmark span + counter.

No-op unless the process is launched with `opentelemetry-instrument`, which
installs the real trace/metric providers. Without it, get_tracer/get_meter
return no-op providers, so this is safe (and free) for local runs.
"""
from __future__ import annotations
from contextlib import contextmanager

from opentelemetry import metrics, trace

_tracer = trace.get_tracer("karakeep_tts")
_meter = metrics.get_meter("karakeep_tts")
_processed = _meter.create_counter(
    "karakeep_tts.bookmarks_processed",
    description="Bookmarks processed, labelled by status (ok|error)",
)


@contextmanager
def track_bookmark(bookmark_id: str, title: str):
    with _tracer.start_as_current_span("process_bookmark") as span:
        span.set_attribute("bookmark.id", bookmark_id)
        span.set_attribute("bookmark.title", title)
        try:
            yield
        except Exception as exc:
            span.record_exception(exc)
            span.set_status(trace.Status(trace.StatusCode.ERROR, str(exc)))
            _processed.add(1, {"status": "error"})
            raise
        else:
            _processed.add(1, {"status": "ok"})
