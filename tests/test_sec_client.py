"""SEC client: User-Agent is sent, requests are throttled, responses are cached, retries back off."""
import pytest
import requests

from src.sec_client import SecClient, SecConfigError, load_user_agent


class FakeResp:
    def __init__(self, status=200, content=b"{}", headers=None):
        self.status_code, self.content, self.headers = status, content, headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))


class FakeSession:
    def __init__(self, responses):
        self.headers, self.calls, self.responses = {}, [], list(responses)

    def get(self, url, timeout=None):
        self.calls.append(url)
        return self.responses.pop(0)


class FakeClock:
    def __init__(self):
        self.t, self.sleeps = 0.0, []

    def now(self):
        return self.t

    def sleep(self, s):
        self.sleeps.append(s)
        self.t += s


def make(tmp_path, responses, rps=4):
    clock = FakeClock()
    sess = FakeSession(responses)
    c = SecClient(user_agent="Test Person test@example.com", cache_dir=tmp_path, max_rps=rps,
                  session=sess, sleep=clock.sleep, clock=clock.now, backoff_base=1.0)
    return c, sess, clock


def test_user_agent_header_is_set(tmp_path):
    c, sess, _ = make(tmp_path, [])
    assert sess.headers["User-Agent"] == "Test Person test@example.com"


def test_missing_user_agent_raises(monkeypatch):
    monkeypatch.setenv("SEC_USER_AGENT", "")
    monkeypatch.setattr("src.sec_client.load_dotenv", lambda *a, **k: None)
    with pytest.raises(SecConfigError):
        load_user_agent()


def test_cache_prevents_second_download(tmp_path):
    c, sess, _ = make(tmp_path, [FakeResp(content=b'{"a": 1}')])
    assert c.get_json("https://data.sec.gov/x.json") == {"a": 1}
    assert c.get_json("https://data.sec.gov/x.json") == {"a": 1}
    assert len(sess.calls) == 1 and c.cache_hits == 1


def test_throttle_spaces_requests(tmp_path):
    c, sess, clock = make(tmp_path, [FakeResp(content=b"1"), FakeResp(content=b"2"), FakeResp(content=b"3")], rps=4)
    for i in range(3):
        c.get(f"https://www.sec.gov/f{i}.htm")
    # 4 req/s -> at least 0.25s between requests; first request never waits
    assert clock.sleeps == pytest.approx([0.25, 0.25])


def test_throttle_never_exceeds_ten_per_second(tmp_path):
    import config
    assert config.SEC_MAX_REQUESTS_PER_SECOND < 10


def test_retries_on_429_with_backoff_then_succeeds(tmp_path):
    c, sess, clock = make(tmp_path, [FakeResp(429), FakeResp(503), FakeResp(content=b"ok")], rps=1000)
    assert c.get("https://www.sec.gov/r.htm") == b"ok"
    assert len(sess.calls) == 3
    backoffs = [s for s in clock.sleeps if s >= 1.0]
    assert backoffs == [1.0, 2.0]


def test_retry_after_header_is_honored(tmp_path):
    c, sess, clock = make(tmp_path, [FakeResp(429, headers={"Retry-After": "7"}), FakeResp(content=b"ok")], rps=1000)
    c.get("https://www.sec.gov/ra.htm")
    assert 7.0 in clock.sleeps


def test_404_is_not_retried(tmp_path):
    c, sess, _ = make(tmp_path, [FakeResp(404)])
    with pytest.raises(requests.HTTPError):
        c.get("https://www.sec.gov/missing.htm")
    assert len(sess.calls) == 1
