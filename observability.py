import hashlib
import os
from contextlib import nullcontext
from typing import Any, Iterable, Mapping


_CONFIGURED = False


def should_capture_payloads(app_env: str, capture_flag: str | bool) -> bool:
    enabled = capture_flag if isinstance(capture_flag, bool) else capture_flag.lower() in {
        "1", "true", "yes", "on",
    }
    return app_env.lower() == "development" and enabled


def _short_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


def build_payload_attributes(
    *,
    prompt: str,
    sql: str | None,
    result_rows: Iterable[Mapping[str, Any]],
    capture_payloads: bool,
) -> dict[str, Any]:
    rows = list(result_rows)
    attributes: dict[str, Any] = {
        "prompt_length": len(prompt),
        "prompt_hash": _short_hash(prompt),
        "sql_length": len(sql or ""),
        "sql_hash": _short_hash(sql or ""),
        "result_row_count": len(rows),
    }
    if capture_payloads:
        attributes.update(
            prompt=prompt,
            sql=sql,
            result_sample=rows[:20],
        )
    return attributes


def configure_observability(engine=None) -> bool:
    """Configure Logfire once; return False when explicitly disabled."""
    global _CONFIGURED
    if _CONFIGURED:
        return True
    if os.environ.get("LOGFIRE_ENABLED", "true").lower() not in {"1", "true", "yes", "on"}:
        return False

    import logfire

    logfire.configure(
        service_name="optimize-agno",
        environment=os.environ.get("APP_ENV", "development"),
        send_to_logfire=os.environ.get("LOGFIRE_SEND_TO_LOGFIRE", "if-token-present"),
        scrubbing=logfire.ScrubbingOptions(
            extra_patterns=[
                "api[_-]?key", "authorization", "database[_-]?url", "mysql_db_url",
                "password", "secret", "token",
            ]
        ),
    )
    logfire.instrument_pydantic(record="failure")
    if engine is not None:
        logfire.instrument_sqlalchemy(engine=engine)
    if os.environ.get("LOGFIRE_SYSTEM_METRICS", "true").lower() in {"1", "true", "yes", "on"}:
        logfire.instrument_system_metrics()
    _CONFIGURED = True
    return True


def span(name: str, **attributes):
    if not _CONFIGURED:
        return nullcontext()
    import logfire
    return logfire.span(name, **attributes)


def info(message: str, **attributes) -> None:
    if _CONFIGURED:
        import logfire
        logfire.info(message, **attributes)
