from dataclasses import dataclass, field
from time import perf_counter
from typing import Any, Callable, Iterable

from guardrails_runtime import GuardrailDecision, GuardrailStatus
from observability import span


@dataclass
class AnalyticsResponse:
    plan: Any = None
    data: Any = None
    blocked: bool = False
    user_message: str = ""
    guardrail_decisions: list[GuardrailDecision] = field(default_factory=list)
    stage_timings_ms: dict[str, float] = field(default_factory=dict)


def _run_stage(name: str, timings: dict[str, float], operation: Callable[[], Any]):
    started = perf_counter()
    with span(f"analytics.{name}"):
        result = operation()
    timings[name] = round((perf_counter() - started) * 1000, 3)
    return result


def _output_context(plan: Any, data: Any) -> str:
    """Supply rendered result metadata to output rails without logging it."""
    if hasattr(data, "columns"):
        columns = [str(column) for column in data.columns]
        sample = data.head(20).to_dict(orient="records")
    elif isinstance(data, list):
        columns = list(data[0]) if data and isinstance(data[0], dict) else []
        sample = data[:20]
    else:
        columns, sample = [], []
    return f"SQL: {plan.sql_used}\nColumns: {columns}\nRendered sample: {sample}"


def execute_request(
    prompt: str,
    *,
    planner: Callable[[str], Any],
    executor: Callable[..., Any],
    rails,
    allowed_tables: Iterable[str],
) -> AnalyticsResponse:
    """Run the guarded plan/execute pipeline with one final SQL execution."""
    response = AnalyticsResponse()
    input_decision = _run_stage(
        "input_rails", response.stage_timings_ms, lambda: rails.check_input(prompt)
    )
    response.guardrail_decisions.append(input_decision)
    if input_decision.status is GuardrailStatus.BLOCK:
        response.blocked = True
        response.user_message = input_decision.user_message
        return response

    response.plan = _run_stage(
        "planning", response.stage_timings_ms, lambda: planner(prompt)
    )
    if response.plan.is_refusal or not response.plan.sql_used:
        response.blocked = bool(response.plan.is_refusal)
        response.user_message = response.plan.explanation
        return response

    response.data = _run_stage(
        "sql_execution",
        response.stage_timings_ms,
        lambda: executor(
            response.plan.sql_used,
            allowed_tables=set(getattr(response.plan, "_allowed_tables", []) or allowed_tables),
        ),
    )
    output_decision = _run_stage(
        "output_rails", response.stage_timings_ms,
        lambda: rails.check_output(_output_context(response.plan, response.data)),
    )
    response.guardrail_decisions.append(output_decision)
    if output_decision.status is GuardrailStatus.BLOCK:
        response.blocked = True
        response.user_message = output_decision.user_message
    return response
