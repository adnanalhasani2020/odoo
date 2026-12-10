"""Run directly with python3 check_policy.py without an Odoo installation."""
from policy import rejection

base = dict(enabled=True, owner=1, member=2, company=3, currency=4,
            buyer=2, debtor=1, store=3, tender=4, start=1, end=5, today=5,
            mode="allow", selected=[10, 11], basket=[10], limit=100, spent=80, total=20)
cases = [
    ({}, None), (dict(today=1), None), (dict(today=6), "inactive"),
    (dict(today=0), "inactive"), (dict(enabled=False), "inactive"),
    (dict(basket=[10, 12]), "not_allowed"), (dict(selected=[]), "not_allowed"),
    (dict(mode="block", basket=[12, 10]), "blocked"),
    (dict(mode="block", basket=[12]), None),
    (dict(total="20.01"), "limit_exceeded"), (dict(total=0), "invalid_amount"),
    (dict(spent=-1), "invalid_amount"), (dict(total="NaN"), "invalid_amount"),
    (dict(basket=[]), "empty_or_invalid_basket"), (dict(owner=2), "invalid_scope"),
    (dict(mode="unknown"), "invalid_mode"),
    (dict(limit="0.3", spent="0.2", total="0.1"), None),
]
cases.extend(({key: 99}, "scope_mismatch") for key in ("buyer", "debtor", "store", "tender"))
for changes, expected in cases:
    actual = rejection(**(base | changes))
    assert actual == expected, (changes, actual, expected)
print(len(cases), "cases passed")
