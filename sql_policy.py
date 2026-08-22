from dataclasses import dataclass
import re
from typing import Iterable

from sqlglot import exp, parse
from sqlglot.errors import ParseError


class SQLPolicyError(ValueError):
    """Raised when generated SQL violates the analytics read-only policy."""


@dataclass(frozen=True)
class ValidatedSQL:
    sql: str
    limit_applied: bool
    tables: tuple[str, ...]


_DANGEROUS_FUNCTIONS = {"SLEEP", "BENCHMARK", "LOAD_FILE"}
_SYSTEM_SCHEMAS = {"information_schema", "mysql", "performance_schema", "sys"}
_SENSITIVE_COLUMN_PATTERN = re.compile(
    r"password|passcode|secret|api[_-]?key|token|ssn|social[_-]?security|"
    r"credit[_-]?card|card[_-]?number|email|phone",
    re.IGNORECASE,
)


def _normalized_table_name(table: exp.Table) -> str:
    parts = [part for part in (table.catalog, table.db, table.name) if part]
    return ".".join(parts).lower()


def enforce_read_only_query(
    sql: str,
    *,
    allowed_tables: Iterable[str],
    dialect: str,
    max_rows: int,
) -> ValidatedSQL:
    """Parse, validate, and cap one generated read-only analytics query."""
    if not sql or max_rows < 1:
        raise SQLPolicyError("SQL and a positive row limit are required")
    if re.search(r"--|/\*|#", sql):
        raise SQLPolicyError("SQL comments are not allowed")
    if re.search(r"\bINTO\s+(?:OUTFILE|DUMPFILE)\b", sql, flags=re.IGNORECASE):
        raise SQLPolicyError("File output is not allowed")

    try:
        statements = [statement for statement in parse(sql, read=dialect) if statement]
    except ParseError as exc:
        raise SQLPolicyError("SQL could not be parsed") from exc
    if len(statements) != 1:
        raise SQLPolicyError("Exactly one SQL statement is allowed")

    statement = statements[0]
    if not isinstance(statement, exp.Query):
        raise SQLPolicyError("Only SELECT/WITH queries are allowed")
    if statement.args.get("locks"):
        raise SQLPolicyError("Locking clauses are not allowed")
    if any(statement.find(kind) for kind in (exp.Insert, exp.Update, exp.Delete, exp.Create, exp.Drop, exp.Alter)):
        raise SQLPolicyError("Mutating SQL is not allowed")

    for column in statement.find_all(exp.Column):
        if _SENSITIVE_COLUMN_PATTERN.search(column.name):
            raise SQLPolicyError("Sensitive columns are not allowed")
    for select in statement.find_all(exp.Select):
        if any(isinstance(projection, exp.Star) for projection in select.expressions):
            raise SQLPolicyError("SELECT * is not allowed")

    for function in statement.find_all(exp.Func):
        name = function.sql_name().upper()
        if isinstance(function, exp.Anonymous):
            name = function.name.upper()
        if name in _DANGEROUS_FUNCTIONS:
            raise SQLPolicyError(f"Function {name} is not allowed")

    cte_names = {cte.alias_or_name.lower() for cte in statement.find_all(exp.CTE)}
    allowed = {name.lower() for name in allowed_tables}
    referenced = []
    for table in statement.find_all(exp.Table):
        normalized = _normalized_table_name(table)
        if not normalized or normalized in cte_names:
            continue
        schema = normalized.split(".", 1)[0] if "." in normalized else ""
        if schema in _SYSTEM_SCHEMAS:
            raise SQLPolicyError(f"System schema {schema} is not allowed")
        if normalized not in allowed:
            raise SQLPolicyError(f"Table {normalized} is not allowed")
        referenced.append(normalized)

    limit = statement.args.get("limit")
    limit_applied = limit is None
    if limit is not None:
        expression = limit.args.get("expression")
        try:
            limit_applied = int(expression.this) > max_rows
        except (AttributeError, TypeError, ValueError):
            raise SQLPolicyError("LIMIT must be a numeric literal")
    if limit_applied:
        statement.limit(max_rows, copy=False)

    return ValidatedSQL(
        sql=statement.sql(dialect=dialect),
        limit_applied=limit_applied,
        tables=tuple(dict.fromkeys(referenced)),
    )
