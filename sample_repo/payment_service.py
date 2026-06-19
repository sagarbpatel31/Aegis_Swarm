from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Transaction:
    transaction_id: str
    order_id: str
    amount: float
    idempotency_key: str


class PaymentService:
    def __init__(self) -> None:
        self._transactions_by_key: dict[str, Transaction] = {}
        self._inventory_by_sku: dict[str, int] = {}
        self._sequence = 0

    def process_payment(self, order_id: str, amount: float, idempotency_key: str) -> Transaction:
        if idempotency_key in self._transactions_by_key:
            return self._transactions_by_key[idempotency_key]

        self._sequence += 1
        transaction = Transaction(
            transaction_id=f"txn-{self._sequence}",
            order_id=order_id,
            amount=amount,
            idempotency_key=idempotency_key,
        )
        self._transactions_by_key[idempotency_key] = transaction
        return transaction

    def calculate_discounted_total(self, subtotal: float, is_loyalty_member: bool) -> float:
        if is_loyalty_member:
            return round(subtotal * 0.90, 2)
        return round(subtotal, 2)

    def set_inventory(self, sku: str, quantity: int) -> None:
        self._inventory_by_sku[sku] = quantity

    def reserve_inventory(self, sku: str, quantity: int) -> int:
        available = self._inventory_by_sku.get(sku, 0)
        if quantity > available:
            raise ValueError("insufficient stock")

        self._inventory_by_sku[sku] = available - quantity
        return self._inventory_by_sku[sku]
