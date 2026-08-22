import logging
import os
import pandas as pd
from sqlalchemy import create_engine, text
from dotenv import load_dotenv
from sql_policy import enforce_read_only_query
load_dotenv()

logger = logging.getLogger(__name__)


DB_URL = os.environ.get("MYSQL_DB_URL")
# DB_URL = os.environ.get("MS_DB_URL")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")
ENGINE = create_engine(DB_URL) if DB_URL else None
if ENGINE is not None:
    logger.info("engine created")
 
def run_sql(
    sql: str,
    *,
    allowed_tables,
    dialect: str | None = None,
    max_rows: int | None = None,
):
    if ENGINE is None:
        raise RuntimeError("MYSQL_DB_URL is not configured")
    selected_dialect = dialect or ENGINE.dialect.name
    selected_max_rows = max_rows or int(os.environ.get("SQL_MAX_ROWS", "1000"))
    validated = enforce_read_only_query(
        sql,
        allowed_tables=allowed_tables,
        dialect=selected_dialect,
        max_rows=selected_max_rows,
    )

    timeout_ms = int(os.environ.get("SQL_TIMEOUT_MS", "15000"))
    logger.info(
        "Executing validated SQL against %d allowed table(s); limit_applied=%s; timeout_ms=%d",
        len(set(allowed_tables)),
        validated.limit_applied,
        timeout_ms,
    )
    try:
        with ENGINE.connect() as connection:
            if ENGINE.dialect.name in {"mysql", "mariadb"}:
                connection.execute(text("SET SESSION MAX_EXECUTION_TIME = :timeout_ms"), {"timeout_ms": timeout_ms})
                try:
                    df = pd.read_sql_query(validated.sql, connection)
                finally:
                    connection.execute(text("SET SESSION MAX_EXECUTION_TIME = 0"))
            elif ENGINE.dialect.name == "postgresql":
                with connection.begin():
                    connection.execute(text("SET LOCAL statement_timeout = :timeout_ms"), {"timeout_ms": timeout_ms})
                    df = pd.read_sql_query(validated.sql, connection)
            else:
                df = pd.read_sql_query(validated.sql, connection)
    except Exception:
        logger.exception("SQL execution failed after read-only policy validation")
        raise
    logger.info("SQL executed successfully — %d row(s), %d column(s)", len(df), len(df.columns))
    return df
