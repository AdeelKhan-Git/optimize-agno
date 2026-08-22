from dataclasses import dataclass
from typing import Mapping, Set

from sqlalchemy import text
from sqlalchemy.engine import Engine


@dataclass(frozen=True)
class LiteralCandidates:
    match_type: str
    values: tuple[str, ...]


def _quote_identifier(identifier: str, dialect: str) -> str:
    quote = "`" if dialect == "mysql" else '"'
    return ".".join(f"{quote}{part}{quote}" for part in identifier.split("."))


def find_literal_candidates(
    engine: Engine,
    *,
    table_name: str,
    column_name: str,
    user_value: str,
    allowed_columns: Mapping[str, Set[str]],
    dialect: str,
    limit: int = 10,
    exact: bool = True,
) -> LiteralCandidates:
    """Resolve a literal using parameterized, bounded database queries."""
    if table_name not in allowed_columns or column_name not in allowed_columns[table_name]:
        raise ValueError("Table or column is not allowed by discovered schema")
    if limit < 1:
        raise ValueError("limit must be positive")

    table_sql = _quote_identifier(table_name, dialect)
    column_sql = _quote_identifier(column_name, dialect)
    with engine.connect() as connection:
        if exact:
            exact_query = text(
                f"SELECT {column_sql} FROM {table_sql} "
                f"WHERE LOWER(CAST({column_sql} AS CHAR)) = LOWER(:value) LIMIT 1"
            )
            row = connection.execute(exact_query, {"value": user_value}).first()
            if row is not None:
                return LiteralCandidates("exact", (str(row[0]),))

        similar_query = text(
            f"SELECT DISTINCT {column_sql} FROM {table_sql} "
            f"WHERE LOWER(CAST({column_sql} AS CHAR)) LIKE LOWER(:pattern) "
            f"ORDER BY CASE WHEN LOWER(CAST({column_sql} AS CHAR)) = LOWER(:value) "
            f"THEN 0 ELSE 1 END, {column_sql} LIMIT :limit"
        )
        rows = connection.execute(
            similar_query,
            {"pattern": f"%{user_value}%", "value": user_value, "limit": limit},
        )
    values = tuple(str(row[0]) for row in rows)
    return LiteralCandidates("similar" if values else "none", values)
