"""Collection case workflow: statuses and the transition rules between them.

Mirrors the state diagram from the Phase 0 design doc. This is the one
place that knows which transitions are legal — application services and API
routers must go through `assert_valid_transition` rather than writing
`case.status = ...` directly, so the rule can never be bypassed.
"""

STATUSES = [
    "new",
    "assigned",
    "contacted",
    "reminder_sent",
    "promise_to_pay",
    "partial_payment",
    "paid",
    "escalated",
    "legal",
    "closed",
]

TRANSITIONS: dict[str, set[str]] = {
    "new": {"assigned"},
    "assigned": {"contacted"},
    "contacted": {"reminder_sent", "escalated"},
    "reminder_sent": {"promise_to_pay", "escalated"},
    "promise_to_pay": {"partial_payment", "paid", "escalated"},
    "partial_payment": {"promise_to_pay", "paid"},
    "escalated": {"legal", "promise_to_pay"},
    "legal": {"closed"},
    "paid": {"closed"},
    "closed": set(),
}


class InvalidTransition(ValueError):
    pass


def assert_valid_transition(current: str, target: str) -> None:
    if target not in STATUSES:
        raise InvalidTransition(f"حالة غير معروفة: {target}")
    allowed = TRANSITIONS.get(current, set())
    if target not in allowed:
        raise InvalidTransition(f"لا يمكن الانتقال من '{current}' إلى '{target}'")
