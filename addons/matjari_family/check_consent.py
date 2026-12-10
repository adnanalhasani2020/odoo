"""Run with python3 check_consent.py, no server required."""
from itertools import product

from consent import transition

states = ("draft", "pending", "accepted", "rejected", "revoked")
roles = ("owner", "member", "stranger")
actions = ("invite", "accept", "reject", "revoke", "leave", "unknown")
expected = {
    ("draft", "owner", "invite"): "pending",
    ("pending", "owner", "revoke"): "revoked",
    ("pending", "member", "accept"): "accepted",
    ("pending", "member", "reject"): "rejected",
    ("rejected", "owner", "invite"): "pending",
    ("accepted", "owner", "revoke"): "revoked",
    ("accepted", "member", "leave"): "revoked",
    ("revoked", "owner", "invite"): "pending",
}

count = 0
for key in product(states, roles, actions):
    assert transition(*key, 3, 3) == expected.get(key), key
    assert transition(*key, 3, 2) is None, key
    count += 2
print(count, "transition checks passed")
