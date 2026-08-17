import json
import logging
import re
from typing import List, Literal, Optional
from pydantic import BaseModel, Field, field_validator
from agno.models.openai import OpenAIChat
from agno.agent import Agent
from agno.models.google import Gemini
from agno.models.ollama import Ollama
from agno.tools.sql import SQLTools
from agno.tools.pandas import PandasTools
from glossary_tools import GlossaryTools, get_distinct_values
from db import ENGINE, GEMINI_API_KEY, OPENAI_API_KEY
import pandas as pd
from instructions import build_instructions, get_schema_text_for_tables
from table_selector import select_tables

logger = logging.getLogger(__name__)


CHART_TYPE_ALIASES = {
    "scatterplot": "scatter",
    "scatter_plot": "scatter",
    "histogram": "histogram",
    "hist": "histogram",
    "boxplot": "table",
    "box": "table",
    "heatmap": "table",
    "area": "line",
    "column": "bar",
    "barchart": "bar",
    "piechart": "pie",
    "linechart": "line",
}

VALID_CHART_TYPES = ("bar", "pie", "line", "table", "scatter", "histogram")

class QueryPlan(BaseModel):
    sql_used: Optional[str] = Field(
        default=None,
        description= "The final SQL SELECT statement that answers the user's question. "
            "You MUST provide a SQL SELECT query for every answer unless "
            "is_refusal is true.",
    )
    chart_type: Literal["bar", "pie", "line", "table", "scatter", "histogram"] = Field(
        default="table",
        description="Best-fit chart type for the shape of this result. Irrelevant when "
        "is_refusal is true — just leave the default.",
    )
    explanation: str = Field(
        ..., description="One or two sentences on what the query does, OR — if is_refusal is "
        "true — a clear, direct message saying you cannot fulfill the request and why."
    )
    is_refusal: bool = Field(
        default=False,
        description="Set to true ONLY when the request cannot be fulfilled at all — e.g. it "
        "requires a write operation (update/insert/delete), or asks for something outside a "
        "read-only data analyst's ability. When true, sql_used must be omitted/null, and "
        "explanation must clearly state you cannot do this and why.",
    )
    insights: Optional[List[str]] = Field(
        default=None,
        description="Optional list of short, concrete analytical findings (trends, outliers, "
        "notable comparisons) if the question asked for analysis rather than just a chart. "
        "Base these only on aggregate computations you actually ran — never invent numbers.",
    )

    @field_validator("chart_type", mode="before")
    @classmethod
    def _normalize_chart_type(cls, value):
        if not isinstance(value, str):
            return "table"
        lowered = value.strip().lower()
        if lowered in VALID_CHART_TYPES:
            return lowered
        return CHART_TYPE_ALIASES.get(lowered, "table")

    @field_validator("insights", mode="before")
    @classmethod
    def _normalize_insights(cls, value):
        if value is None:
            return value
        normalized = []
        for item in value:
            if isinstance(item, str):
                normalized.append(item)
            elif isinstance(item, dict):
                text = item.get("message") or item.get("text") or item.get("insight")
                normalized.append(text if text else str(item))
            else:
                normalized.append(str(item))
        return normalized

def build_agent(schema_text: str):

    return Agent(
        # model=Ollama(id="granite4.1:30b", options={"temperature": 0.1,"num_ctx": 16384}),
        # model=OpenAIChat(id="gpt-4o", api_key=OPENAI_API_KEY),
        model=Gemini(id="gemini-3.5-flash-lite",api_key=GEMINI_API_KEY),
        tools=[
            SQLTools(
                db_engine=ENGINE,
                enable_list_tables=False,
                enable_describe_table=False,
                enable_run_sql_query=True,
                ),
            GlossaryTools(),
            PandasTools(),
            
        ],
        output_schema=QueryPlan,
        use_json_mode=True,
        description=( 
            "You are a data analyst agent with direct access to a SQL database via your tools.\n"
             ),
        instructions=build_instructions(schema_text),
        markdown=False,
    )


# ============================================================================
# SECTION: SQL literal-value validator — catches hallucinated/ambiguous
# filter values that the agent's own SQL used, before we trust it
# ============================================================================
def _extract_literal_filters(sql: str):
    filters = []
    eq_pattern = r"(\w+(?:\.\w+)?)\s*=\s*'([^']*)'"
    for col, val in re.findall(eq_pattern, sql):
        filters.append((col.split(".")[-1], [val]))

    in_pattern = r"(\w+(?:\.\w+)?)\s+IN\s*\(([^)]*)\)"
    for col, values_blob in re.findall(in_pattern, sql, flags=re.IGNORECASE):
        values = re.findall(r"'([^']*)'", values_blob)
        if values:
            filters.append((col.split(".")[-1], values))

    return filters


def _extract_main_table(sql: str):
    match = re.search(r"FROM\s+([\w\.]+)", sql, flags=re.IGNORECASE)
    return match.group(1) if match else None


def _validate_literals(sql: str):
    table = _extract_main_table(sql)

    if not table:
        return []

    problems = []

    for column, values in _extract_literal_filters(sql):
        try:
            # Get all real stored values for this column
            actual_values_raw = get_distinct_values(table, column)

            # Normalize values safely
            actual_values_lower = {
                str(v).strip().lower()
                for v in actual_values_raw
                if v is not None
            }

        except Exception as e:
            logger.debug(
                "_validate_literals could not sample %s.%s: %s",
                table,
                column,
                e,
            )
            continue

        for v in values:

            v_lower = str(v).strip().lower()

            # =====================================================
            # 1. EXACT MATCH
            # =====================================================
            #
            # If the SQL value exists exactly in the database,
            # ACCEPT IT.
            #
            # Example:
            #
            # SQL value: EIC
            #
            # DB values:
            #   EIC
            #   Co-EIC
            #
            # EIC is an exact match, therefore Co-EIC must NOT
            # cause a retry.
            # =====================================================

            if v_lower in actual_values_lower:

                logger.debug(
                    "Exact database value confirmed: %s.%s = %r",
                    table,
                    column,
                    v,
                )

                # IMPORTANT:
                # Do NOT check similar values after an exact match.
                continue

            # =====================================================
            # 2. NO EXACT MATCH
            # =====================================================
            #
            # Only now should we look for similar values.
            # =====================================================

            similar_others = [
                other
                for other in actual_values_raw
                if other is not None
                and str(other).strip().lower() != v_lower
                and (
                    v_lower in str(other).strip().lower()
                    or str(other).strip().lower() in v_lower
                )
            ]

            # =====================================================
            # 3. HALLUCINATED VALUE
            # =====================================================

            if not similar_others:

                sample = actual_values_raw[:10]

                logger.warning(
                    "HALLUCINATED value detected: %s.%s = %r "
                    "does not exist. Real values include: %s",
                    table,
                    column,
                    v,
                    sample,
                )

                problems.append(
                    f"HALLUCINATED: column '{column}' does not actually "
                    f"contain the value '{v}'. "
                    f"Real stored values include: {sample}"
                )

                continue

            # =====================================================
            # 4. NO EXACT MATCH + SIMILAR VALUES
            # =====================================================
            #
            # Example:
            #
            # User/SQL value:
            #   Chief Editor
            #
            # DB:
            #   Editor-in-Chief
            #   Co-Chief Editor
            #
            # No exact match exists, so this deserves attention.
            # =====================================================

            logger.warning(
                "AMBIGUOUS value detected: %s.%s = %r "
                "has similar-but-different values: %s",
                table,
                column,
                v,
                similar_others,
            )

            problems.append(
                f"AMBIGUOUS: column '{column}' was filtered to '{v}', "
                f"but these DIFFERENT stored values are similar: "
                f"{similar_others}. "
                f"Resolve this using the exact stored value or "
                f"resolve_filter_value()."
            )

    return problems



def plan(user_prompt: str, _max_retries: int = 2, _schema_text: str = None):
    logger.info("plan() called (retries left=%d) — prompt: %r", _max_retries, user_prompt)

    if _schema_text is None:
        selected_tables = select_tables(user_prompt)
        _schema_text = get_schema_text_for_tables(selected_tables)
        logger.info("plan() selected %d table(s) for this question", len(selected_tables))

    agent = build_agent(_schema_text)
    response = agent.run(user_prompt)
    content = response.content

    result = None
    if isinstance(content, QueryPlan):
        result = content
    elif isinstance(content, str):
        logger.warning("Model returned a raw string instead of structured output — attempting JSON parse")
        cleaned = content.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.strip("`")
            if cleaned.lower().startswith("json"):
                cleaned = cleaned[4:].strip()
        try:
            data = json.loads(cleaned)
            result = QueryPlan(**data)
        except Exception:
            logger.error("Failed to parse model output as QueryPlan. Raw response: %r", content)
            raise RuntimeError(
                f"Agent did not return valid structured output. Raw response: {content!r}"
            )
    else:
        logger.error("Unexpected response content type: %s", type(content))
        raise RuntimeError(f"Unexpected response content type: {type(content)}")

    logger.info(
        "plan() result — is_refusal=%s, sql_used=%r, chart_type=%s",
        result.is_refusal, result.sql_used, result.chart_type,
    )

    if result.sql_used and not result.is_refusal and _max_retries > 0:
        problems = _validate_literals(result.sql_used)
        # problems += _validate_glossary_coverage(result.sql_used, user_prompt)
        if problems:
            logger.warning(
                "Validation found %d problem(s), triggering retry (retries left after this=%d): %s",
                len(problems), _max_retries - 1, problems,
            )
            correction_prompt = (
                f"Your previous SQL was:\n{result.sql_used}\n\n"
                f"This SQL has problems:\n" + "\n".join(f"- {p}" for p in problems) +
                f"\n\nRe-answer the original question: {user_prompt!r}\n"
                f"Use resolve_filter_value(table_name, column_name, user_value) to find the "
                f"correct real stored value(s) before writing new SQL — it checks the FULL set "
                f"of distinct values, not a capped sample, so it will find the right value even "
                f"in high-cardinality columns. Use exactly what it returns. Do NOT set "
                f"is_refusal — you must still produce a working sql_used."
            )
            # --- CHANGED: pass _schema_text through so the retry reuses the SAME
            # table selection as the original attempt, instead of re-running
            # select_tables() against correction_prompt (which contains SQL and
            # error text, not natural language — a much worse input for the
            # selector, and could pick a different/inconsistent table set than
            # the attempt it's supposed to be fixing). ---
            retried = plan(correction_prompt, _max_retries=_max_retries - 1, _schema_text=_schema_text)

            if retried.sql_used:
                logger.info("Retry produced usable SQL — using retried result")
                return retried
            if result.sql_used:
                logger.info("Retry produced nothing usable — falling back to original (imperfect) result")
                return result
            logger.warning("Neither original nor retry produced usable SQL — marking as refusal")
            result.is_refusal = True
            if not result.explanation:
                result.explanation = (
                    "Could not confidently resolve ambiguous filter values for this "
                    "question after retrying — please rephrase with more specific wording."
                )
            return result


    if not result.sql_used and not result.is_refusal and _max_retries > 0:
        logger.warning("No SQL produced and not a refusal — triggering retry to force real SQL")
        correction_prompt = (
            f"Re-answer the original question: {user_prompt!r}\n"
            f"You did not produce any SQL last time and instead only wrote an explanation. "
            f"This question needs a real SQL query — write one (e.g. a SELECT DISTINCT for "
            f"a listing request) and put it in sql_used. Do not describe values from a "
            f"lookup tool in your explanation instead of running real SQL."
        )
        # --- CHANGED: same reasoning as above — reuse the original schema_text. ---
        retried = plan(correction_prompt, _max_retries=_max_retries - 1, _schema_text=_schema_text)
        if retried.sql_used or retried.is_refusal:
            return retried
        return result

    return result