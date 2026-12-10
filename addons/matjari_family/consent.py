"""Allowed transitions for one store-specific invitation."""
TRANSITIONS = {
    ("owner", "invite"): ({"draft", "rejected", "revoked"}, "pending"),
    ("member", "accept"): ({"pending"}, "accepted"),
    ("member", "reject"): ({"pending"}, "rejected"),
    ("owner", "revoke"): ({"pending", "accepted"}, "revoked"),
    ("member", "leave"): ({"accepted"}, "revoked"),
}


def transition(state, role, decision, version, expected):
    if version != expected:
        return None
    sources, target = TRANSITIONS.get((role, decision), ((), None))
    return target if state in sources else None
