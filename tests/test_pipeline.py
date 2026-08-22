from dataclasses import dataclass

from guardrails_runtime import GuardrailDecision, GuardrailStatus
from pipeline import execute_request


@dataclass
class Plan:
    sql_used: str | None
    explanation: str
    is_refusal: bool = False
    _allowed_tables: list[str] | None = None


class BlockingRails:
    def check_input(self, prompt):
        return GuardrailDecision(GuardrailStatus.BLOCK, "policy", "blocked")

    def check_output(self, text):
        raise AssertionError("output rail should not run")


class PassingRails:
    def check_input(self, prompt):
        return GuardrailDecision(GuardrailStatus.PASS, "fast_path")

    def check_output(self, text):
        return GuardrailDecision(GuardrailStatus.PASS, "fast_path")


def test_blocked_input_never_calls_planner_or_database():
    def unexpected(*args, **kwargs):
        raise AssertionError("blocked request reached a protected dependency")

    result = execute_request(
        "drop customer data",
        planner=unexpected,
        executor=unexpected,
        rails=BlockingRails(),
        allowed_tables={"analytics.orders"},
    )

    assert result.blocked is True
    assert result.user_message == "blocked"


def test_successful_request_executes_final_sql_exactly_once():
    executions = []

    def executor(sql, **kwargs):
        executions.append((sql, kwargs))
        return [{"total": 42}]

    result = execute_request(
        "total revenue",
        planner=lambda prompt: Plan("SELECT 42 AS total", "Calculates total revenue"),
        executor=executor,
        rails=PassingRails(),
        allowed_tables={"analytics.orders"},
    )

    assert result.blocked is False
    assert result.data == [{"total": 42}]
    assert len(executions) == 1
    assert executions[0][1]["allowed_tables"] == {"analytics.orders"}
    assert set(result.stage_timings_ms) == {"input_rails", "planning", "sql_execution", "output_rails"}


def test_selected_table_allowlist_is_passed_to_the_executor():
    executions = []

    def executor(sql, **kwargs):
        executions.append(kwargs)
        return [{"total": 42}]

    plan = Plan("SELECT 42 AS total", "Calculates total revenue", _allowed_tables=["analytics.orders"])
    execute_request(
        "total revenue",
        planner=lambda prompt: plan,
        executor=executor,
        rails=PassingRails(),
        allowed_tables={"analytics.orders", "analytics.customers"},
    )

    assert executions[0]["allowed_tables"] == {"analytics.orders"}
