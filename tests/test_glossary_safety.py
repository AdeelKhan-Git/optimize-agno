import sys
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine

import glossary_tools


def test_distinct_lookup_rejects_model_supplied_identifiers_outside_schema(monkeypatch):
    monkeypatch.setattr(glossary_tools, "ENGINE", create_engine("sqlite:///:memory:"))
    monkeypatch.setitem(
        sys.modules,
        "instructions",
        SimpleNamespace(SCHEMA_DETAILS={"analytics.orders": {"line": "analytics.orders: id (INT)"}}),
    )

    with pytest.raises(ValueError, match="not allowed"):
        glossary_tools.get_distinct_values("analytics.orders; DROP TABLE users", "id")

