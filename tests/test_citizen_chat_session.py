"""SessionStore: session -> thread map and the sliding-window rate limiter."""

import threading

from citizen_chat.session import SessionStore


def test_thread_map_set_get_and_reset():
    store = SessionStore()
    assert store.get_thread_id("s1") is None
    store.set_thread_id("s1", "t-1")
    store.set_thread_id("s2", "t-2")
    assert store.get_thread_id("s1") == "t-1"
    store.set_thread_id("s1", "t-1b")  # replaced
    assert store.get_thread_id("s1") == "t-1b"
    store.reset("s1")
    assert store.get_thread_id("s1") is None
    assert store.get_thread_id("s2") == "t-2"  # other sessions untouched
    store.reset("unknown")  # no error


def test_clear_empties_threads_and_rate_counters():
    store = SessionStore()
    store.set_thread_id("s1", "t-1")
    assert store.check_rate_limit("s1", 1, 10, now=100.0) == (True, 0)
    assert store.check_rate_limit("s1", 1, 10, now=101.0)[0] is False
    store.clear()
    assert store.get_thread_id("s1") is None
    assert store.check_rate_limit("s1", 1, 10, now=102.0) == (True, 0)


def test_rate_limit_allows_up_to_the_maximum_then_reports_retry_after():
    store = SessionStore()
    assert store.check_rate_limit("s1", 2, 10, now=100.0) == (True, 0)
    assert store.check_rate_limit("s1", 2, 10, now=101.0) == (True, 0)
    allowed, retry_after = store.check_rate_limit("s1", 2, 10, now=102.0)
    assert not allowed
    assert retry_after == 8  # the oldest request (t=100) leaves the window at t=110


def test_rejected_requests_do_not_extend_the_window():
    store = SessionStore()
    store.check_rate_limit("s1", 1, 10, now=100.0)
    for t in (101.0, 105.0, 109.0):
        assert store.check_rate_limit("s1", 1, 10, now=t)[0] is False
    assert store.check_rate_limit("s1", 1, 10, now=110.0) == (True, 0)


def test_window_slides_one_request_at_a_time():
    store = SessionStore()
    store.check_rate_limit("s1", 2, 10, now=100.0)
    store.check_rate_limit("s1", 2, 10, now=105.0)
    assert store.check_rate_limit("s1", 2, 10, now=109.0) == (False, 1)
    # t=100 has left the window, t=105 is still inside: exactly one slot is free again.
    assert store.check_rate_limit("s1", 2, 10, now=110.5) == (True, 0)
    allowed, retry_after = store.check_rate_limit("s1", 2, 10, now=111.0)
    assert not allowed
    assert retry_after == 4  # t=105 leaves at t=115


def test_retry_after_is_at_least_one_second():
    store = SessionStore()
    store.check_rate_limit("s1", 1, 10, now=100.0)
    allowed, retry_after = store.check_rate_limit("s1", 1, 10, now=109.9)
    assert not allowed
    assert retry_after == 1


def test_sessions_are_limited_independently():
    store = SessionStore()
    assert store.check_rate_limit("a", 1, 60, now=100.0)[0]
    assert not store.check_rate_limit("a", 1, 60, now=101.0)[0]
    assert store.check_rate_limit("b", 1, 60, now=101.0)[0]


def test_injected_clock_is_used_when_now_is_not_given():
    ticks = iter([100.0, 101.0, 102.0])
    store = SessionStore(clock=lambda: next(ticks))
    assert store.check_rate_limit("s1", 2, 10) == (True, 0)
    assert store.check_rate_limit("s1", 2, 10) == (True, 0)
    assert store.check_rate_limit("s1", 2, 10) == (False, 8)


def test_concurrent_requests_never_exceed_the_limit():
    store = SessionStore()
    results: list[bool] = []
    lock = threading.Lock()

    def hit():
        allowed, _ = store.check_rate_limit("s1", 5, 60, now=100.0)
        with lock:
            results.append(allowed)

    threads = [threading.Thread(target=hit) for _ in range(40)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results.count(True) == 5
    assert results.count(False) == 35
