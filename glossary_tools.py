# import json
# import logging
# import os
# import pandas as pd
# from agno.tools import Toolkit
# from db import ENGINE
# import re
# from rapidfuzz import fuzz

# logger = logging.getLogger(__name__)

# GLOSSARY_PATH = os.path.join(os.path.dirname(__file__), "column_glossary.json")


# class GlossaryTools(Toolkit):

#     def __init__(self):
#         super().__init__(name="glossary_tools")
#         self._glossary = self._load()
#         self.register(self.get_column_codes)
#         self.register(self.get_sample_values)
#         self.register(self.list_documented_columns)
#         self.register(self.resolve_filter_value)

#     # ------------------------------------------------------------------ #
#     # internal helpers
#     # ------------------------------------------------------------------ #

#     def _load(self) -> dict:
#         if not os.path.exists(GLOSSARY_PATH):
#             return {}
#         with open(GLOSSARY_PATH, "r") as f:
#             return json.load(f)

#     def _lookup_key(self, table_name: str, column_name: str):

#         exact_key = f"{table_name}.{column_name}"
#         if exact_key in self._glossary:
#             return exact_key, self._glossary[exact_key]

#         bare_table = table_name.split(".")[-1]
#         target_suffix = f"{bare_table}.{column_name}"

#         for glossary_key, mapping in self._glossary.items():
#             glossary_bare = glossary_key.split(".")
#             # last two segments of the glossary key = table.column
#             if len(glossary_bare) >= 2 and ".".join(glossary_bare[-2:]) == target_suffix:
#                 return glossary_key, mapping

#         return exact_key, None

#     # ------------------------------------------------------------------ #
#     # tools exposed to the agent
#     # ------------------------------------------------------------------ #

#     def get_column_codes(self, table_name: str, column_name: str):
#         key, mapping = self._lookup_key(table_name, column_name)
#         if not mapping:
#             logger.info("get_column_codes(%s, %s) -> no documented mapping", table_name, column_name)
#             return (
#                 f"No documented mapping for {key}. Call get_sample_values to see "
#                 f"the actual stored values, and do not assume their meaning."
#             )
#         logger.info("get_column_codes(%s, %s) -> %s", table_name, column_name, mapping)
#         return json.dumps(mapping)

#     def get_sample_values(self, table_name: str, column_name: str):
#         query = (
#             f"SELECT DISTINCT {column_name} FROM {table_name} "
#             f"WHERE {column_name} IS NOT NULL"
#         )
#         try:
#             df = pd.read_sql_query(query, ENGINE)
#             all_values = df[column_name].astype(str).tolist()
#             logger.info(
#                 "get_sample_values(%s, %s) -> %d distinct value(s), truncated=%s",
#                 table_name, column_name, len(all_values), len(all_values) > 30,
#             )
#             return json.dumps({
#                 "values": all_values[:30],
#                 "truncated": len(all_values) > 30,
#                 "total_distinct_count": len(all_values),
#             })
#         except Exception as e:
#             logger.warning("get_sample_values(%s, %s) failed: %s", table_name, column_name, e)
#             return f"Could not sample values for {table_name}.{column_name}: {e}"

#     def list_documented_columns(self):
#         logger.info("list_documented_columns() -> %d documented column(s)", len(self._glossary))
#         return json.dumps(list(self._glossary.keys()))


#     def resolve_filter_value(self,table_name: str,column_name: str,user_value: str):
#         logger.info("resolve_filter_value(%s, %s, user_value=%r) called", table_name, column_name, user_value)

#         query = f"""
#         SELECT DISTINCT {column_name}
#         FROM {table_name}
#         WHERE {column_name} IS NOT NULL
#         """

#         try:
#             df = pd.read_sql_query(query, ENGINE)
#         except Exception as e:
#             logger.warning("resolve_filter_value(%s, %s) query failed: %s", table_name, column_name, e)
#             return json.dumps({
#                 "match_type": "error",
#                 "values": [],
#                 "message": str(e)
#             })

#         values = df[column_name].astype(str).tolist()
#         # ---------------------------------------
#         # Check glossary mappings FIRST
#         # ---------------------------------------

#         _, mapping = self._lookup_key(table_name, column_name)

#         if mapping:
#             user_norm = self._normalize(user_value)

#             matches = []

#             for stored_value, meaning in mapping.items():

#                 if stored_value == "meaning":
#                     continue

#                 score = fuzz.token_set_ratio(
#                     self._normalize(meaning),
#                     user_norm
#                 )

#                 if score >= 80:
#                     matches.append(stored_value)
                   

#             if matches:
#                 logger.info("resolve_filter_value(%s, %s, %r) -> match_type=glossary, values=%s", table_name, column_name, user_value, matches)
#                 return json.dumps({
#                     "match_type": "glossary",
#                     "values": matches
#                 })
#         # -----------------------
#         # exact
#         # -----------------------

#         for v in values:
#             if v.lower() == user_value.lower():
#                 logger.info("resolve_filter_value(%s, %s, %r) -> match_type=exact, value=%r", table_name, column_name, user_value, v)
#                 return json.dumps({
#                     "match_type": "exact",
#                     "values": [v]
#                 })

#         # -----------------------
#         # normalized
#         # -----------------------

#         normalized = self._normalize(user_value)

#         matches = []

#         for v in values:
#             if self._normalize(v) == normalized:
#                 matches.append(v)

#         if matches:
#             logger.info("resolve_filter_value(%s, %s, %r) -> match_type=normalized, values=%s", table_name, column_name, user_value, matches)
#             return json.dumps({
#                 "match_type": "normalized",
#                 "values": matches
#             })

#         # -----------------------
#         # fuzzy
#         # -----------------------

#         scored = []

#         for v in values:

#             score = fuzz.token_set_ratio(
#                 normalized,
#                 self._normalize(v)
#             )

#             if score >= 80:
#                 scored.append((v, score))

#         scored.sort(key=lambda x: x[1], reverse=True)

#         if scored:
#             logger.info(
#                 "resolve_filter_value(%s, %s, %r) -> match_type=fuzzy, top_values=%s, scores=%s",
#                 table_name, column_name, user_value, [x[0] for x in scored][:5], [x[1] for x in scored][:5],
#             )
#             return json.dumps({

#                 "match_type": "fuzzy",

#                 "values": [x[0] for x in scored],

#                 "scores": [x[1] for x in scored]

#             })

#         logger.warning("resolve_filter_value(%s, %s, %r) -> match_type=none — no match found at all", table_name, column_name, user_value)
#         return json.dumps({

#             "match_type": "none",

#             "values": []

#         })
#     def _normalize(self, text: str) -> str:
#         text = text.lower()

#         text = text.replace("&", "and")

#         text = re.sub(r"[-_/]", " ", text)

#         text = re.sub(r"[^\w\s]", "", text)

#         text = re.sub(r"\s+", " ", text)

#         return text.strip()

import json
import logging
import os
import time
from functools import lru_cache
import pandas as pd
from agno.tools import Toolkit
from db import ENGINE
import re
from rapidfuzz import fuzz

logger = logging.getLogger(__name__)

GLOSSARY_PATH = os.path.join(os.path.dirname(__file__), "column_glossary.json")

# Distinct-value lookups (get_sample_values, resolve_filter_value, and
# agno_agent._validate_literals all need "every distinct value in this
# column") are cached here for a short TTL and shared across all of them.
# At 500+ tables, the same table.column is frequently queried 2-3x within
# a single question (once to resolve a filter, once to validate it, maybe
# once more on a retry) — this collapses that into one DB round trip.
_DISTINCT_CACHE_TTL_SECONDS = 300
_distinct_cache: dict = {}


def get_distinct_values(table_name: str, column_name: str) -> list:
    """Shared, cached 'SELECT DISTINCT column FROM table' — used by
    GlossaryTools and by agno_agent._validate_literals so the same
    lookup isn't repeated against the database within one request."""
    cache_key = (table_name, column_name)
    cached = _distinct_cache.get(cache_key)
    now = time.time()
    if cached and (now - cached[0]) < _DISTINCT_CACHE_TTL_SECONDS:
        return cached[1]

    query = (
        f"SELECT DISTINCT {column_name} FROM {table_name} "
        f"WHERE {column_name} IS NOT NULL"
    )
    df = pd.read_sql_query(query, ENGINE)
    values = df[column_name].astype(str).tolist()
    _distinct_cache[cache_key] = (now, values)
    return values


def _glossary_mtime() -> float:
    return os.path.getmtime(GLOSSARY_PATH) if os.path.exists(GLOSSARY_PATH) else 0.0


@lru_cache(maxsize=1)
def _load_glossary_cached(_mtime: float):
    """Loaded once per file version, not once per GlossaryTools()
    instantiation. build_agent() (in agno_agent.py) constructs a new
    GlossaryTools on every plan() call, including retries — without this
    cache that means re-reading and re-parsing the JSON file every single
    time. Keyed on mtime so editing column_glossary.json (e.g. adding a
    new documented column) is picked up automatically without a restart.

    Also builds a table.column -> full_key index once here, so lookups
    for a bare/unqualified table name don't need to linearly scan every
    glossary entry on every call — matters once this file covers
    hundreds of tables' worth of documented columns.
    """
    if not os.path.exists(GLOSSARY_PATH):
        return {}, {}
    with open(GLOSSARY_PATH, "r") as f:
        glossary = json.load(f)

    suffix_index = {}
    for glossary_key in glossary:
        parts = glossary_key.split(".")
        if len(parts) >= 2:
            suffix_index[".".join(parts[-2:])] = glossary_key

    return glossary, suffix_index


def _load_glossary():
    return _load_glossary_cached(_glossary_mtime())


class GlossaryTools(Toolkit):

    def __init__(self):
        super().__init__(name="glossary_tools")
        self._glossary, self._suffix_index = _load_glossary()
        self.register(self.get_column_codes)
        self.register(self.get_sample_values)
        self.register(self.list_documented_columns)
        self.register(self.resolve_filter_value)

    # ------------------------------------------------------------------ #
    # internal helpers
    # ------------------------------------------------------------------ #

    def _lookup_key(self, table_name: str, column_name: str):

        exact_key = f"{table_name}.{column_name}"
        if exact_key in self._glossary:
            return exact_key, self._glossary[exact_key]

        bare_table = table_name.split(".")[-1]
        target_suffix = f"{bare_table}.{column_name}"

        glossary_key = self._suffix_index.get(target_suffix)
        if glossary_key:
            return glossary_key, self._glossary[glossary_key]

        return exact_key, None

    # ------------------------------------------------------------------ #
    # tools exposed to the agent
    # ------------------------------------------------------------------ #

    def get_column_codes(self, table_name: str, column_name: str):
        key, mapping = self._lookup_key(table_name, column_name)
        if not mapping:
            logger.info("get_column_codes(%s, %s) -> no documented mapping", table_name, column_name)
            return (
                f"No documented mapping for {key}. Call get_sample_values to see "
                f"the actual stored values, and do not assume their meaning."
            )

        # "meaning" is a column-level description (what this column is FOR /
        # why it exists), kept separate from the value codes. Different
        # columns can share overlapping value labels (e.g. both jtype and
        # IsOpenAccess have an "open access" value) while serving totally
        # different purposes — the meaning field is what lets the agent
        # tell those apart instead of guessing from the column name.
        codes = {k: v for k, v in mapping.items() if k != "meaning"}
        result = {
            "column": key,
            "meaning": mapping.get("meaning") or "(no column description documented yet)",
            "codes": codes if codes else "(no coded values documented for this column)",
        }
        logger.info("get_column_codes(%s, %s) -> %s", table_name, column_name, result)
        return json.dumps(result)

    def get_sample_values(self, table_name: str, column_name: str):
        try:
            all_values = get_distinct_values(table_name, column_name)
            logger.info(
                "get_sample_values(%s, %s) -> %d distinct value(s), truncated=%s",
                table_name, column_name, len(all_values), len(all_values) > 30,
            )
            return json.dumps({
                "values": all_values[:30],
                "truncated": len(all_values) > 30,
                "total_distinct_count": len(all_values),
            })
        except Exception as e:
            logger.warning("get_sample_values(%s, %s) failed: %s", table_name, column_name, e)
            return f"Could not sample values for {table_name}.{column_name}: {e}"

    def list_documented_columns(self):
        logger.info("list_documented_columns() -> %d documented column(s)", len(self._glossary))
        return json.dumps(list(self._glossary.keys()))


    def resolve_filter_value(self,table_name: str,column_name: str,user_value: str):
        logger.info("resolve_filter_value(%s, %s, user_value=%r) called", table_name, column_name, user_value)

        try:
            values = get_distinct_values(table_name, column_name)
        except Exception as e:
            logger.warning("resolve_filter_value(%s, %s) query failed: %s", table_name, column_name, e)
            return json.dumps({
                "match_type": "error",
                "values": [],
                "message": str(e)
            })
        # ---------------------------------------
        # Check glossary mappings FIRST
        # ---------------------------------------

        _, mapping = self._lookup_key(table_name, column_name)

        if mapping:
            user_norm = self._normalize(user_value)

            matches = []

            for stored_value, meaning in mapping.items():

                if stored_value == "meaning":
                    continue
                
                score = fuzz.token_set_ratio(
                    self._normalize(meaning),
                    user_norm
                )

                if score >= 80:
                    matches.append(stored_value)
                   

            if matches:
                logger.info("resolve_filter_value(%s, %s, %r) -> match_type=glossary, values=%s", table_name, column_name, user_value, matches)
                return json.dumps({
                    "match_type": "glossary",
                    "values": matches
                })
        # -----------------------
        # exact
        # -----------------------

        for v in values:
            if v.lower() == user_value.lower():
                logger.info("resolve_filter_value(%s, %s, %r) -> match_type=exact, value=%r", table_name, column_name, user_value, v)
                return json.dumps({
                    "match_type": "exact",
                    "values": [v]
                })

        # -----------------------
        # normalized
        # -----------------------

        normalized = self._normalize(user_value)

        matches = []

        for v in values:
            if self._normalize(v) == normalized:
                matches.append(v)

        if matches:
            logger.info("resolve_filter_value(%s, %s, %r) -> match_type=normalized, values=%s", table_name, column_name, user_value, matches)
            return json.dumps({
                "match_type": "normalized",
                "values": matches
            })

        # -----------------------
        # fuzzy
        # -----------------------

        scored = []

        for v in values:

            score = fuzz.token_set_ratio(
                normalized,
                self._normalize(v)
            )

            if score >= 80:
                scored.append((v, score))

        scored.sort(key=lambda x: x[1], reverse=True)

        if scored:
            logger.info(
                "resolve_filter_value(%s, %s, %r) -> match_type=fuzzy, top_values=%s, scores=%s",
                table_name, column_name, user_value, [x[0] for x in scored][:5], [x[1] for x in scored][:5],
            )
            return json.dumps({

                "match_type": "fuzzy",

                "values": [x[0] for x in scored],

                "scores": [x[1] for x in scored]

            })

        logger.warning("resolve_filter_value(%s, %s, %r) -> match_type=none — no match found at all", table_name, column_name, user_value)
        return json.dumps({

            "match_type": "none",

            "values": []

        })
    def _normalize(self, text: str) -> str:
        text = text.lower()

        text = text.replace("&", "and")

        text = re.sub(r"[-_/]", " ", text)

        text = re.sub(r"[^\w\s]", "", text)

        text = re.sub(r"\s+", " ", text)

        return text.strip()