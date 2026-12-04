"""Structured JSON logging with PII redaction.

Citizen report text is never logged; phone numbers / emails are masked and
coordinates are rounded to ~1 km before they reach a log line.
"""
import json
import logging
import re
import sys
from datetime import datetime, timezone

from . import config

_PHONE = re.compile(r"(\+?88)?01[3-9]\d{8}")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_LATLON = re.compile(r"\b(\d{2}\.\d{2})\d+\b")


def redact(value):
    if isinstance(value, str):
        value = _PHONE.sub("[PHONE]", value)
        value = _EMAIL.sub("[EMAIL]", value)
        value = _LATLON.sub(r"\1", value)
        return value
    if isinstance(value, dict):
        return {k: ("[REDACTED]" if k in ("text", "phone", "email", "reporter") else redact(v))
                for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    if isinstance(value, float):
        return round(value, 2)
    return value


class JsonFormatter(logging.Formatter):
    def format(self, record):
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "msg": redact(record.getMessage()),
        }
        extra = getattr(record, "extra_fields", None)
        if extra:
            payload.update(redact(extra))
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=True, default=str)  # ASCII-safe on Windows consoles


def setup_logging():
    root = logging.getLogger()
    if getattr(root, "_nrw_configured", False):
        return
    root.setLevel(config.LOG_LEVEL)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    fmt = JsonFormatter()
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    root.addHandler(sh)
    try:
        config.LOG_DIR.mkdir(parents=True, exist_ok=True)
        fh = logging.FileHandler(config.LOG_DIR / "app.log", encoding="utf-8")
        fh.setFormatter(fmt)
        root.addHandler(fh)
    except OSError:
        pass
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    root._nrw_configured = True


def log(logger_name, msg, level=logging.INFO, **fields):
    logging.getLogger(logger_name).log(level, msg, extra={"extra_fields": fields})
