from sample_repo.payment_service import PaymentService


def test_process_payment_creates_transaction() -> None:
    service = PaymentService()

    transaction = service.process_payment("order-123", 149.99, "idem-1")

    assert transaction.transaction_id == "txn-1"
    assert transaction.order_id == "order-123"
    assert transaction.amount == 149.99


def test_process_payment_is_idempotent_for_duplicate_requests() -> None:
    service = PaymentService()

    first = service.process_payment("order-123", 149.99, "idem-1")
    second = service.process_payment("order-123", 149.99, "idem-1")

    assert second == first
    assert second.transaction_id == "txn-1"


def test_process_payment_creates_distinct_transactions_for_distinct_keys() -> None:
    service = PaymentService()

    first = service.process_payment("order-123", 149.99, "idem-1")
    second = service.process_payment("order-123", 149.99, "idem-2")

    assert first.transaction_id == "txn-1"
    assert second.transaction_id == "txn-2"


def test_calculate_discounted_total_applies_loyalty_discount() -> None:
    service = PaymentService()

    total = service.calculate_discounted_total(200.0, is_loyalty_member=True)

    assert total == 180.0


def test_calculate_discounted_total_keeps_standard_total_for_regular_customer() -> None:
    service = PaymentService()

    total = service.calculate_discounted_total(200.0, is_loyalty_member=False)

    assert total == 200.0


def test_reserve_inventory_reduces_available_units() -> None:
    service = PaymentService()
    service.set_inventory("sku-1", 5)

    remaining = service.reserve_inventory("sku-1", 2)

    assert remaining == 3


def test_reserve_inventory_blocks_negative_stock() -> None:
    service = PaymentService()
    service.set_inventory("sku-1", 2)

    try:
        service.reserve_inventory("sku-1", 3)
    except ValueError as exc:
        assert str(exc) == "insufficient stock"
    else:
        raise AssertionError("Expected reserve_inventory to reject insufficient stock.")
