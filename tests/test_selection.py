from selection import select_tables_deterministically


SCHEMA = {
    "analytics.orders": {
        "line": "analytics.orders: order_id (INT), customer_id (INT), total_amount (DECIMAL)",
        "fk_tables": ["analytics.customers"],
    },
    "analytics.customers": {
        "line": "analytics.customers: customer_id (INT), customer_name (VARCHAR), city (VARCHAR)",
        "fk_tables": [],
    },
    "analytics.inventory": {
        "line": "analytics.inventory: product_id (INT), quantity_on_hand (INT)",
        "fk_tables": [],
    },
}


def test_confident_name_matches_skip_the_model_selector():
    result = select_tables_deterministically(
        "total amount from orders by customer",
        SCHEMA,
        confidence_threshold=0.45,
    )

    assert result.confident is True
    assert result.tables == ("analytics.customers", "analytics.orders")


def test_unknown_business_language_falls_back_to_semantic_selection():
    result = select_tables_deterministically(
        "show the commercial momentum of our portfolio",
        SCHEMA,
        confidence_threshold=0.45,
    )

    assert result.confident is False
    assert result.tables == ()


def test_selection_is_bounded_before_fk_expansion():
    result = select_tables_deterministically(
        "orders customers inventory quantity total amount city",
        SCHEMA,
        confidence_threshold=0.2,
        max_tables=2,
    )

    assert len(result.direct_tables) <= 2

