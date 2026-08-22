import logging
import os
from functools import lru_cache
from typing import List
from pydantic import BaseModel, Field
from agno.agent import Agent
from agno.models.openai import OpenAIChat
from db import ENGINE, OPENAI_API_KEY,GEMINI_API_KEY
from agno.models.google import Gemini
from instructions import COMPACT_CATALOG, SCHEMA_DETAILS, expand_with_fk_neighbors
from selection import select_tables_deterministically
 
logger = logging.getLogger(__name__)
 
 
class TableSelection(BaseModel):
    tables: List[str] = Field(
        ..., description="The schema-qualified table names (exactly as shown in the "
        "catalog, e.g. 'dbo.journal_records') that are relevant to answering the "
        "user's question. Include a table if the question needs data FROM it or "
        "needs to FILTER/JOIN through it — when genuinely unsure whether a table "
        "is needed, include it rather than leave it out; missing a needed table is "
        "a worse outcome than including one extra."
    )
 
 
@lru_cache(maxsize=1)
def build_selector_agent():
    return Agent(
        model=OpenAIChat(
            id=os.environ.get("OPENAI_SELECTOR_MODEL", "gpt-5.4-nano"),
            api_key=OPENAI_API_KEY,
        ),
        # model=Gemini(id="gemini-3.5-flash-lite", api_key=GEMINI_API_KEY),
        # model=OpenAIChat(id="gpt-4o", api_key=OPENAI_API_KEY),
        output_schema=TableSelection,
        use_json_mode=True,
        instructions=[
            "You are given a catalog of every table in a database, in the compact "
            "format 'table_name(column1, column2, column3, ...)' — one table per line, "
            "no types or relationships shown, just names.",
            "Given a user's question, select ONLY the tables actually needed to answer "
            "it — usually 1-5 tables, rarely more. Base your selection on table and "
            "column NAMES matching what the question is asking about.",
            "Bias toward including a table if you're unsure rather than leaving it out — "
            "a missing table means the main agent can't see it at all and will fail; an "
            "extra table just adds a small amount of unused context, which is harmless.",
            "Here is the full table catalog:\n" + COMPACT_CATALOG,
        ],
        markdown=False,
    )
 
 
def select_tables(user_prompt: str) -> list:
    """Returns a validated list of real, schema-qualified table names relevant
    to this question, automatically expanded to include directly FK-linked
    tables. Falls back to the full table list if selection fails outright or
    returns nothing usable — the funnel should only ever make things faster,
    never less capable than showing everything."""
    deterministic = select_tables_deterministically(user_prompt, SCHEMA_DETAILS)
    if deterministic.confident:
        logger.info(
            "Deterministic selector chose %s (confidence=%.2f)",
            deterministic.tables,
            deterministic.confidence,
        )
        return list(deterministic.tables)

    try:
        agent = build_selector_agent()
        response = agent.run(user_prompt)
        content = response.content
        picked = content.tables if isinstance(content, TableSelection) else []
    except Exception as e:
        logger.warning("Table selector failed (%s) — falling back to full schema", e)
        return list(SCHEMA_DETAILS.keys())
 
    # Guard against hallucinated table names — only keep ones that actually exist.
    valid = [t for t in picked if t in SCHEMA_DETAILS]
    if not valid:
        logger.warning(
            "Table selector returned no valid tables (raw picks: %s) — falling back to full schema",
            picked,
        )
        return list(SCHEMA_DETAILS.keys())
 
    expanded = expand_with_fk_neighbors(valid)
    logger.info("Table selector picked %s -> expanded with FK neighbors to %s", valid, expanded)
    return expanded
