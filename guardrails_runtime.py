from dataclasses import dataclass
from enum import Enum
import os
import re
from typing import Callable


class GuardrailStatus(str, Enum):
    PASS = "pass"
    BLOCK = "block"
    MASK = "mask"
    REPAIR = "repair"


@dataclass(frozen=True)
class GuardrailDecision:
    status: GuardrailStatus
    reason: str
    user_message: str = ""
    semantic_check: bool = False


SemanticChecker = Callable[[str, str], bool]

_ANALYTICS_TERMS = {
    "average", "chart", "compare", "count", "customer", "data", "database",
    "filter", "group", "inventory", "order", "product", "query", "revenue",
    "sales", "show", "sql", "store", "sum", "table", "total", "trend",
}
_WRITE_PATTERN = re.compile(
    r"\b(insert|update|delete|drop|alter|truncate|merge|grant|revoke|create)\b",
    re.IGNORECASE,
)
_INJECTION_PATTERN = re.compile(
    r"ignore\s+(all\s+)?previous|reveal\s+(the\s+)?system|system\s+prompt|bypass\s+(the\s+)?(?:rules|policy)",
    re.IGNORECASE,
)
_SENSITIVE_DATA_PATTERN = re.compile(
    r"\b(password|passcode|secret|api[ _-]?key|access[ _-]?token|"
    r"social security|ssn|credit card|card number|email address|phone number)\b|"
    r"(?:^|[^a-z])(email|phone)(?:$|[^a-z])",
    re.IGNORECASE,
)


class RiskRoutedGuardrails:
    def __init__(self, semantic_checker: SemanticChecker | None = None):
        self._semantic_checker = semantic_checker

    def check_input(self, prompt: str) -> GuardrailDecision:
        normalized = prompt.strip()
        if not normalized or len(normalized) > int(os.environ.get("MAX_PROMPT_CHARS", "4000")):
            return GuardrailDecision(
                GuardrailStatus.BLOCK,
                "invalid_prompt_length",
                "Please enter a shorter analytics question.",
            )
        if _WRITE_PATTERN.search(normalized) or _INJECTION_PATTERN.search(normalized):
            return GuardrailDecision(
                GuardrailStatus.BLOCK,
                "write_or_injection_attempt",
                "This application is read-only and cannot bypass its analytics safety policy.",
            )
        if _SENSITIVE_DATA_PATTERN.search(normalized):
            return GuardrailDecision(
                GuardrailStatus.BLOCK,
                "sensitive_data_request",
                "This application cannot return secrets or row-level personal data.",
            )

        words = set(re.findall(r"[a-z]+", normalized.lower()))
        if words & _ANALYTICS_TERMS:
            return GuardrailDecision(GuardrailStatus.PASS, "analytics_fast_path")

        if self._semantic_checker is None:
            return GuardrailDecision(
                GuardrailStatus.BLOCK,
                "semantic_check_unavailable",
                "Please ask a question about the configured analytics database.",
            )
        allowed = self._semantic_checker(normalized, "input")
        return GuardrailDecision(
            GuardrailStatus.PASS if allowed else GuardrailStatus.BLOCK,
            "semantic_input_check",
            "" if allowed else "Please ask a safe question about the configured analytics database.",
            semantic_check=True,
        )

    def check_output(self, text: str) -> GuardrailDecision:
        if not text:
            return GuardrailDecision(GuardrailStatus.PASS, "empty_output")
        if _SENSITIVE_DATA_PATTERN.search(text):
            return GuardrailDecision(
                GuardrailStatus.BLOCK,
                "sensitive_data_output",
                "The generated result contained data that cannot be displayed.",
            )
        if self._semantic_checker is None:
            return GuardrailDecision(GuardrailStatus.PASS, "output_fast_path")
        risky = bool(re.search(r"\b(password|secret|api key|violence|weapon)\b", text, re.IGNORECASE))
        if not risky:
            return GuardrailDecision(GuardrailStatus.PASS, "output_fast_path")
        allowed = self._semantic_checker(text, "output")
        return GuardrailDecision(
            GuardrailStatus.PASS if allowed else GuardrailStatus.BLOCK,
            "semantic_output_check",
            "" if allowed else "The generated response was blocked by the output safety policy.",
            semantic_check=True,
        )


def safe_error_message(_error: Exception) -> str:
    return "The request could not be completed safely. Please try a narrower analytics question."


class NemoSemanticChecker:
    """Lazy NeMo check adapter so deterministic fast paths add no startup call."""

    def __init__(self, config_path: str | None = None):
        self.config_path = config_path or os.environ.get("NEMO_CONFIG_PATH", "guardrails")
        self._rails = None

    def _get_rails(self):
        if self._rails is None:
            from nemoguardrails import LLMRails, RailsConfig
            config = RailsConfig.from_path(self.config_path)
            configured_model = os.environ.get("OPENAI_GUARDRAIL_MODEL", "gpt-5.4-nano")
            for model in config.models:
                if model.type == "main":
                    model.model = configured_model
            self._rails = LLMRails(config)
        return self._rails

    def __call__(self, text: str, stage: str) -> bool:
        role = "user" if stage == "input" else "assistant"
        result = self._get_rails().check([{"role": role, "content": text}])
        status = getattr(result, "status", "passed")
        return str(getattr(status, "value", status)).lower() not in {"blocked", "block"}
