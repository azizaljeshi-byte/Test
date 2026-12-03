import json

from stockwatch import pivot_watch as pw


def q(price, state="REGULAR"):
    return {"market_state": state, "live_price": price}


class FakeProvider:
    def __init__(self, quotes):
        self.quotes = quotes

    def bulk_quotes(self, tickers):
        return {t: self.quotes.get(t) for t in tickers}


ITEMS = [{"ticker": "AAA", "pivot": 10.0, "pattern": "high tight flag"}, {"ticker": "BBB", "pivot": 20.0, "pattern": "flat base"}]


def test_alert_only_when_price_is_through_the_pivot():
    sent = []
    state = {}
    out = pw.run_once(ITEMS, FakeProvider({"AAA": q(10.2), "BBB": q(19.9)}), state, send=lambda *a, **k: sent.append(a) or "sent")
    assert out == ["AAA"] and state == {"AAA": 10.0} and len(sent) == 1
    assert "AAA traded through its pivot $10.00" in sent[0][1]


def test_each_pivot_is_alerted_once_even_after_a_restart():
    state = {"AAA": 10.0}
    assert pw.run_once(ITEMS, FakeProvider({"AAA": q(11)}), state, send=lambda *a, **k: "sent") == []
    state = {"AAA": 9.0}  # the pivot changed: alert again
    assert pw.run_once(ITEMS, FakeProvider({"AAA": q(11)}), state, send=lambda *a, **k: "sent") == ["AAA"]


def test_pre_market_and_missing_quotes_never_alert():
    assert pw.due(ITEMS, {"AAA": q(12, "PRE"), "BBB": None}, {}) == []


def test_failed_push_is_retried_and_not_marked_sent():
    def boom(*a, **k):
        raise pw.notify.DeliveryError("down")

    state = {}
    assert pw.run_once(ITEMS, FakeProvider({"AAA": q(11)}), state, send=boom) == [] and state == {}


def test_not_configured_is_not_marked_sent():
    state = {}
    assert pw.run_once(ITEMS, FakeProvider({"AAA": q(11)}), state, send=lambda *a, **k: "not configured") == [] and state == {}


def test_list_file_is_cleaned(tmp_path):
    f = tmp_path / "l.json"
    f.write_text(json.dumps([{"ticker": " aaa ", "pivot": "10"}, {"ticker": "AAA", "pivot": 11}, {"ticker": "X"}, {"pivot": 3}, {"ticker": "Z", "pivot": -1}]))
    assert pw.load_list(f) == [{"ticker": "AAA", "pivot": 10.0, "pattern": "pattern"}]
    assert pw.load_list(tmp_path / "none.json") == []
