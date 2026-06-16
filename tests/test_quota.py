from app.services.quota import decide_quota


def test_quota_allowed() -> None:
    decision = decide_quota(is_blocked=False, is_admin=False, used_today=9, daily_limit=10)
    assert decision.allowed
    assert decision.reason is None


def test_quota_exceeded() -> None:
    decision = decide_quota(is_blocked=False, is_admin=False, used_today=10, daily_limit=10)
    assert not decision.allowed
    assert decision.reason == "quota_exceeded"


def test_admin_bypasses_quota() -> None:
    decision = decide_quota(is_blocked=False, is_admin=True, used_today=999, daily_limit=10)
    assert decision.allowed
    assert decision.limit is None


def test_blocked_user_rejected() -> None:
    decision = decide_quota(is_blocked=True, is_admin=True, used_today=0, daily_limit=10)
    assert not decision.allowed
    assert decision.reason == "blocked"
