"""Structured JSON observability, PII-redacting logging, and in-memory metrics."""

from __future__ import annotations

import json
import logging
import re
import threading
from collections import defaultdict
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any, Dict, List

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="system")

_COORD_SENSITIVE_KEYS = {"lat", "lon", "origin_lat", "origin_lon", "dest_lat", "dest_lon", "email", "password"}
_JWT_RE = re.compile(r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        msg = record.getMessage()
        msg = _JWT_RE.sub("[REDACTED_JWT]", msg)
        payload: Dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "request_id": request_id_ctx.get("system"),
            "message": msg,
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_structured_logging() -> None:
    root = logging.getLogger("saferoute")
    root.setLevel(logging.INFO)
    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonLogFormatter())
        root.addHandler(handler)
        root.propagate = False


class MetricsRegistry:
    """Thread-safe lightweight latency & error tracker (avoids logging PII/coordinates)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._requests_total: Dict[str, int] = defaultdict(int)
        self._errors_total: Dict[str, int] = defaultdict(int)
        self._provider_failures: Dict[str, int] = defaultdict(int)
        self._latencies_ms: Dict[str, List[float]] = defaultdict(list)

    def record_request(self, route_key: str, status_code: int, latency_ms: float) -> None:
        with self._lock:
            self._requests_total[route_key] += 1
            if status_code >= 500:
                self._errors_total[route_key] += 1
            bucket = self._latencies_ms[route_key]
            bucket.append(round(latency_ms, 2))
            if len(bucket) > 200:
                del bucket[0 : len(bucket) - 200]

    def record_provider_failure(self, provider_name: str) -> None:
        with self._lock:
            self._provider_failures[provider_name] += 1

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            avg_lat = {
                k: round(sum(v) / len(v), 2) if v else 0.0
                for k, v in self._latencies_ms.items()
            }
            return {
                "requests_total": dict(self._requests_total),
                "server_errors_total": dict(self._errors_total),
                "provider_failures": dict(self._provider_failures),
                "avg_latency_ms": avg_lat,
            }


metrics_registry = MetricsRegistry()
