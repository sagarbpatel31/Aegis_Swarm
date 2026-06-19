from __future__ import annotations


def infer_failure_shape(report: dict[str, object]) -> str:
    fault_category = str(report.get("suspected_fault_category") or "unknown-fault")
    failing_tests = " ".join(str(item).lower() for item in report.get("failing_tests", []))
    assertion = str(report.get("failing_assertion_summary") or "").lower()
    affected_component = str(report.get("affected_component") or "").lower()
    excerpt = " ".join(str(item).lower() for item in report.get("stack_trace_excerpt", []))
    combined = " ".join(part for part in (failing_tests, assertion, affected_component, excerpt) if part)

    if "duplicate-charge-protection" in fault_category:
        if "transaction_id" in combined or "duplicate requests created a new transaction id" in combined:
            return "duplicate-charge-protection:transaction-identity-mismatch"
        return "duplicate-charge-protection:replay-guard-missing"

    if "discount-formula-drift" in fault_category:
        if "discounted total" in combined or "loyalty discount" in combined:
            return "discount-formula-drift:loyalty-discount-mismatch"
        return "discount-formula-drift:pricing-branch-regression"

    if "inventory-guard-removal" in fault_category:
        if "insufficient stock" in combined or "raise valueerror" in combined:
            return "inventory-guard-removal:insufficient-stock-guard-missing"
        return "inventory-guard-removal:reservation-validation-regression"

    return f"{fault_category}:general-regression"
