from sqlalchemy import create_engine, text

from literal_lookup import find_literal_candidates


def _engine_with_roles():
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE roles (role_name TEXT)"))
        connection.execute(
            text("INSERT INTO roles(role_name) VALUES ('Editor'), ('Co-Editor'), ('Reviewer')")
        )
    return engine


def test_returns_exact_value_without_loading_every_distinct_value():
    result = find_literal_candidates(
        _engine_with_roles(),
        table_name="roles",
        column_name="role_name",
        user_value="Editor",
        allowed_columns={"roles": {"role_name"}},
        dialect="sqlite",
        limit=5,
    )

    assert result.match_type == "exact"
    assert result.values == ("Editor",)


def test_returns_only_a_bounded_set_of_similar_values():
    result = find_literal_candidates(
        _engine_with_roles(),
        table_name="roles",
        column_name="role_name",
        user_value="Editor",
        allowed_columns={"roles": {"role_name"}},
        dialect="sqlite",
        limit=2,
        exact=False,
    )

    assert result.match_type == "similar"
    assert result.values == ("Editor", "Co-Editor")


def test_rejects_model_supplied_identifiers_outside_schema_allowlist():
    try:
        find_literal_candidates(
            _engine_with_roles(),
            table_name="roles; DROP TABLE roles",
            column_name="role_name",
            user_value="Editor",
            allowed_columns={"roles": {"role_name"}},
            dialect="sqlite",
        )
    except ValueError as exc:
        assert "not allowed" in str(exc)
    else:
        raise AssertionError("unsafe identifier was accepted")

