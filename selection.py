from dataclasses import dataclass
import re
from typing import Mapping


_STOP_WORDS = {
    "a", "an", "and", "are", "by", "for", "from", "in", "of", "on",
    "our", "show", "the", "to", "with",
}


@dataclass(frozen=True)
class DeterministicSelection:
    tables: tuple[str, ...]
    direct_tables: tuple[str, ...]
    confidence: float
    confident: bool


def _tokens(text: str) -> set[str]:
    tokens = set()
    for token in re.findall(r"[a-z0-9]+", text.lower()):
        if token in _STOP_WORDS or len(token) < 2:
            continue
        tokens.add(token)
        if token.endswith("s") and len(token) > 3:
            tokens.add(token[:-1])
    return tokens


def select_tables_deterministically(
    user_prompt: str,
    schema_details: Mapping[str, Mapping[str, object]],
    *,
    confidence_threshold: float = 0.45,
    max_tables: int = 5,
) -> DeterministicSelection:
    """Select obvious schema matches without paying for a model call."""
    prompt_tokens = _tokens(user_prompt)
    if not prompt_tokens:
        return DeterministicSelection((), (), 0.0, False)

    ranked = []
    for table_name, info in schema_details.items():
        schema_tokens = _tokens(f"{table_name} {info.get('line', '')}")
        overlap = prompt_tokens & schema_tokens
        score = len(overlap) / len(prompt_tokens)
        if overlap:
            ranked.append((score, table_name))
    ranked.sort(key=lambda item: (-item[0], item[1]))

    confidence = ranked[0][0] if ranked else 0.0
    if confidence < confidence_threshold:
        return DeterministicSelection((), (), confidence, False)

    cutoff = max(confidence_threshold / 2, confidence * 0.55)
    direct = tuple(name for score, name in ranked if score >= cutoff)[:max_tables]
    expanded = set(direct)
    for name in direct:
        expanded.update(
            linked for linked in schema_details[name].get("fk_tables", [])
            if linked in schema_details
        )
    for name, info in schema_details.items():
        if any(linked in direct for linked in info.get("fk_tables", [])):
            expanded.add(name)

    return DeterministicSelection(
        tables=tuple(sorted(expanded)),
        direct_tables=direct,
        confidence=confidence,
        confident=True,
    )
