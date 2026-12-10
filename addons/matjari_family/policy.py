"""Preflight only. The posting service must supply authoritative totals."""
from decimal import Decimal, InvalidOperation


def rejection(*, enabled, owner, member, company, currency, buyer, debtor,
              store, tender, start, end, today, mode, selected, basket,
              limit, spent, total):
    if not enabled or not (start <= today <= end):
        return "inactive"
    if not all((owner, member, company, currency)) or owner == member:
        return "invalid_scope"
    if (buyer, debtor, store, tender) != (member, owner, company, currency):
        return "scope_mismatch"
    if not basket or not all(basket):
        return "empty_or_invalid_basket"
    products = set(basket)
    if mode == "allow":
        if not products.issubset(selected):
            return "not_allowed"
    elif mode == "block":
        if products.intersection(selected):
            return "blocked"
    else:
        return "invalid_mode"
    try:
        cap, used, amount = (Decimal(str(v)) for v in (limit, spent, total))
    except InvalidOperation:
        return "invalid_amount"
    if not all(v.is_finite() for v in (cap, used, amount)):
        return "invalid_amount"
    if cap <= 0 or used < 0 or amount <= 0:
        return "invalid_amount"
    if used + amount > cap:
        return "limit_exceeded"
    return None
