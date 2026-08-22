from sqlalchemy import create_engine, text

import db


def test_run_sql_uses_the_policy_and_executes_once(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE orders (id INTEGER)"))
        connection.execute(text("INSERT INTO orders(id) VALUES (1), (2), (3)"))
    monkeypatch.setattr(db, "ENGINE", engine)

    dataframe = db.run_sql(
        "SELECT id FROM orders ORDER BY id",
        allowed_tables={"orders"},
        dialect="sqlite",
        max_rows=2,
    )

    assert dataframe["id"].tolist() == [1, 2]


def test_run_sql_rejects_an_unselected_table_before_execution(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    monkeypatch.setattr(db, "ENGINE", engine)

    try:
        db.run_sql(
            "SELECT * FROM secrets",
            allowed_tables={"orders"},
            dialect="sqlite",
        )
    except ValueError as exc:
        assert "not allowed" in str(exc)
    else:
        raise AssertionError("unselected table was executed")

