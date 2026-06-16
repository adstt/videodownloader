from app.services.abuse_control import decide_abuse_controls


def test_abuse_controls_allowed() -> None:
    decision = decide_abuse_controls(
        is_admin=False,
        active_jobs=1,
        max_active_jobs=2,
        recent_failures=1,
        failure_threshold=3,
        cooldown_minutes=30,
    )
    assert decision.allowed
    assert decision.reason is None


def test_queue_limit_reached() -> None:
    decision = decide_abuse_controls(
        is_admin=False,
        active_jobs=2,
        max_active_jobs=2,
        recent_failures=0,
        failure_threshold=3,
        cooldown_minutes=30,
    )
    assert not decision.allowed
    assert decision.reason == "queue_limit_reached"


def test_failure_cooldown_reached() -> None:
    decision = decide_abuse_controls(
        is_admin=False,
        active_jobs=0,
        max_active_jobs=2,
        recent_failures=3,
        failure_threshold=3,
        cooldown_minutes=30,
    )
    assert not decision.allowed
    assert decision.reason == "failure_cooldown"


def test_admin_bypasses_abuse_controls() -> None:
    decision = decide_abuse_controls(
        is_admin=True,
        active_jobs=99,
        max_active_jobs=2,
        recent_failures=99,
        failure_threshold=3,
        cooldown_minutes=30,
    )
    assert decision.allowed
    assert decision.reason is None
