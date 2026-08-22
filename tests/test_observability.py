from observability import build_payload_attributes, should_capture_payloads


def test_payload_capture_requires_development_and_explicit_opt_in():
    assert should_capture_payloads("development", "true") is True
    assert should_capture_payloads("production", "true") is False
    assert should_capture_payloads("development", "false") is False


def test_production_attributes_exclude_prompt_sql_and_rows():
    attributes = build_payload_attributes(
        prompt="revenue for alice@example.com",
        sql="SELECT * FROM customers WHERE email='alice@example.com'",
        result_rows=[{"email": "alice@example.com"}],
        capture_payloads=False,
    )

    assert "prompt" not in attributes
    assert "sql" not in attributes
    assert "result_sample" not in attributes
    assert attributes["prompt_length"] == 29
    assert len(attributes["prompt_hash"]) == 16


def test_development_payload_sample_is_bounded_to_twenty_rows():
    rows = [{"row": number} for number in range(25)]
    attributes = build_payload_attributes(
        prompt="orders",
        sql="SELECT * FROM orders",
        result_rows=rows,
        capture_payloads=True,
    )

    assert attributes["prompt"] == "orders"
    assert attributes["sql"] == "SELECT * FROM orders"
    assert len(attributes["result_sample"]) == 20

