import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import pytest

from wayout import collect
from wayout.coingecko import CoinGecko, CoinGeckoError
from wayout.depth import (HARD_MONEY, estimate_proceeds, headline,
                          max_sale_for_impact, to_float)
from wayout.jupiter import Jupiter, JupiterError, cannot_sell, check_sale
from wayout.sample import SampleClient, SampleQuoter, mint_for

SOL = "So11111111111111111111111111111111111111112"


def test_proceeds_never_exceed_cash_or_paper():
    for paper in (1, 1_000, 10_000, 10_000_000):
        for cash in (10, 5_000, 2_000_000):
            got = estimate_proceeds(paper, cash)
            assert 0 < got < min(paper, cash)


def test_known_value():
    # Selling a bag equal to the cash side of an x*y=k pool returns half of it.
    assert estimate_proceeds(100_000, 100_000) == pytest.approx(50_000)


def test_max_sale_matches_impact():
    sale = max_sale_for_impact(90_000, 0.10)
    assert sale == pytest.approx(10_000)
    assert 1 - estimate_proceeds(sale, 90_000) / sale == pytest.approx(0.10)


@pytest.mark.parametrize("bad", [None, "", "abc", "nan", "inf"])
def test_to_float_rejects_junk(bad):
    assert to_float(bad) is None


def test_bridged_tokens_are_excluded():
    assert collect.solana_native_mint({"solana": "A"}) == "A"
    assert collect.solana_native_mint({"solana": "A", "": ""}) == "A"
    assert collect.solana_native_mint({"solana": "A", "ethereum": "0x1"}) is None
    assert collect.solana_native_mint({}) is None


def pool(address, base, quote, **attrs):
    return {"attributes": {"address": address, **attrs},
            "relationships": {"base_token": {"data": {"id": f"solana_{base}"}},
                              "quote_token": {"data": {"id": f"solana_{quote}"}}}}


def test_cash_side_follows_which_side_the_money_is_on():
    response = {"data": [pool("p1", "TKN", SOL), pool("p2", SOL, "TKN"),
                         pool("p3", "TKN", "OTHERMEME")]}
    pools = collect.cash_pools(response, "TKN")
    assert [(p["address"], p["cash_side"]) for p in pools] == [("p1", "quote"), ("p2", "base")]
    sides = dict(base_token_liquidity_usd="7", quote_token_liquidity_usd="3")
    collect.apply_composition(pools, {"data": [pool("p1", "TKN", SOL, **sides),
                                               pool("p2", SOL, "TKN", **sides)]})
    assert [p["cash_usd"] for p in pools] == [3.0, 7.0]


def test_missing_composition_is_not_guessed():
    class NoComposition(SampleClient):
        def pools_with_composition(self, addresses):
            return {"data": []}

    snapshot = collect.build_snapshot(NoComposition(), sample=True)
    assert snapshot["headline"] == {"tokens_measured": 0}
    assert all(t["cash_usd"] is None for t in snapshot["tokens"])


def test_sample_snapshot_totals():
    snapshot = collect.build_snapshot(SampleClient(), sample=True)
    head = snapshot["headline"]
    assert head["tokens_measured"] == 5          # FJORD has no cash pool
    assert head["total_cash_usd"] == pytest.approx(1_663_000)
    assert head["total_market_cap_usd"] == pytest.approx(154_600_000)
    assert head["tokens_cannot_absorb_10k"] == 2  # BRAVO and DELTA
    assert head["cash_share_of_reported"] == pytest.approx(1 / 2.1)
    assert snapshot["tokens"][-1]["status"] == "no_cash_pool"


def test_headline_empty():
    assert headline([]) == {"tokens_measured": 0}


class MockApi(BaseHTTPRequestHandler):
    """Serves the sample data over real HTTP using the real URL layout."""
    seen, throttle = [], {"left": 1}

    def log_message(self, *args):
        pass

    def do_GET(self):
        url = urlparse(self.path)
        query = parse_qs(url.query)
        MockApi.seen.append((url.path, query, self.headers.get("x-cg-pro-api-key")))
        if MockApi.throttle["left"]:
            MockApi.throttle["left"] -= 1
            self.send_response(429)
            self.end_headers()
            return
        sample, parts = SampleClient(), url.path.strip("/").split("/")
        if url.path == "/coins/markets":
            body = sample.solana_markets(int(query["page"][0]))
        elif url.path == "/coins/list":
            body = sample.coin_platforms()
        elif parts[3:5] == ["tokens", "multi"]:
            body = sample.tokens(parts[-1].split(","))
        elif "tokens" in parts:
            body = sample.token_pools(parts[4])
        elif "multi" in parts:
            body = sample.pools_with_composition(parts[-1].split(","))
        else:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())


@pytest.fixture
def server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), MockApi)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def test_command_line_end_to_end_over_http(server, tmp_path, monkeypatch):
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("COINGECKO_API_KEY", "test-key")
    monkeypatch.setenv("COINGECKO_PLAN", "pro")
    monkeypatch.setenv("COINGECKO_BASE_URL", server)
    MockApi.seen, MockApi.throttle = [], {"left": 1}
    out = tmp_path / "snapshot.json"
    assert collect.main(["--out", str(out), "--no-quotes"]) == 0
    assert json.loads(out.read_text())["headline"]["tokens_measured"] == 5
    assert all(key == "test-key" for _, _, key in MockApi.seen)
    composed = [q for path, q, _ in MockApi.seen if "/pools/multi/" in path]
    assert composed and all(q["include_composition"] == ["true"] for q in composed)


def test_auth_failure_is_reported(server, monkeypatch):
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    MockApi.throttle = {"left": 0}
    client = CoinGecko("k", base_url=server, pause=0)
    with pytest.raises(CoinGeckoError, match="HTTP 404"):
        client.get("/nope")


def test_key_required():
    with pytest.raises(ValueError):
        CoinGecko("")


def test_live_check_cash_matches_hand_sum():
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parents[1] / "docs" / "live_check.py"
    spec = importlib.util.spec_from_file_location("live_check", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    kmno = next(t for t in module.build()["tokens"] if t["symbol"] == "KMNO")
    assert kmno["cash_usd"] == sum([68550, 18727, 18819, 12678, 488, 805, 264, 222, 565, 177, 87, 99])
    assert kmno["reported_liquidity_usd"] == sum(row[5] for row in module.POOLS["KMNO"])


class Scripted:
    def __init__(self, *answers):
        self.answers, self.amounts = list(answers), []

    def quote(self, mint, amount_raw):
        self.amounts.append(amount_raw)
        return self.answers.pop(0)


TOKEN = {"mint": "M", "price_usd": 2.0, "decimals": 6}


def test_sale_is_compared_with_the_small_quote():
    quoter = Scripted({"out_usd": 99.0, "hops": 1}, {"out_usd": 7920.0, "hops": 3})
    check = check_sale(quoter, TOKEN)
    assert quoter.amounts == [50_000_000, 5_000_000_000]
    assert check["status"] == "ok" and check["loss_pct"] == pytest.approx(20.0)
    assert cannot_sell(check) is True


@pytest.mark.parametrize("answers,status,verdict", [
    ([None], "no_quote", None),
    ([{"out_usd": 3.0, "hops": 1}], "price_mismatch", None),
    ([{"out_usd": 100.0, "hops": 1}, None], "no_route_at_size", True),
    ([{"out_usd": 100.0, "hops": 1}, {"out_usd": 9950.0, "hops": 2}], "ok", False),
])
def test_quote_outcomes(answers, status, verdict):
    check = check_sale(Scripted(*answers), TOKEN)
    assert check["status"] == status
    assert cannot_sell(check) is verdict


def test_missing_decimals_is_left_unchecked():
    assert check_sale(Scripted(), {**TOKEN, "decimals": None}) == {"status": "unchecked"}


def test_quotes_reach_the_headline():
    snapshot = collect.build_snapshot(SampleClient(), quoter=SampleQuoter(), sample=True)
    head = snapshot["headline"]
    assert head["quotes_checked"] == 5               # FJORD cannot be quoted
    assert head["pool_flagged_checked"] == 2         # BRAVO and DELTA
    assert head["pool_flagged_but_sellable"] == 1    # DELTA clears with deeper routing
    assert head["quotes_cannot_sell_10k"] == 1       # BRAVO
    assert head["quotes_won_by_market_maker"] == 1   # DELTA


def test_quoter_gives_up_when_the_service_is_down():
    class Down:
        calls = 0

        def quote(self, mint, amount_raw):
            Down.calls += 1
            raise JupiterError("HTTP 503")

    tokens = [{**TOKEN, "symbol": str(i)} for i in range(30)]
    collect.add_quotes(Down(), tokens, lambda message: None)
    assert Down.calls == collect.GIVE_UP_AFTER
    assert {t["quote"]["status"] for t in tokens} == {"unchecked"}


@pytest.mark.parametrize("name", ["SpaceX (Republic Pre-IPO)", "Micron Technology (Backpack Securities)",
                                  "Tesla xStock", "Tokenized Gold", "Anthropic PreStocks"])
def test_tokenized_assets_are_excluded(name):
    assert collect.TOKENIZED.search(name)


@pytest.mark.parametrize("name", ["Backpack", "Raydium", "Jito"])
def test_ordinary_tokens_are_kept(name):
    assert not collect.TOKENIZED.search(name)


def test_listed_reserve_fills_a_gap_in_composition():
    pools = collect.cash_pools({"data": [pool("p1", "TKN", SOL, reserve_in_usd="50")]}, "TKN")
    collect.apply_composition(pools, {"data": [pool("p1", "TKN", SOL, quote_token_liquidity_usd="3")]})
    assert pools[0]["reserve_usd"] == 50.0


class MockJupiter(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        amount = parse_qs(urlparse(self.path).query)["amount"][0]
        assert urlparse(self.path).path == "/swap/v2/order"
        status, body = {"1": (200, {"outAmount": "2500000", "routePlan": [{}, {}], "router": "okx"}),
                        "2": (400, {"error": "Insufficient liquidity"}),
                        "3": (401, {}),
                        "4": (200, {"outAmount": "0", "errorMessage": "Failed to get quotes"}),
                        "5": (400, {"error": "Invalid inputMint"})}[amount]
        self.send_response(status)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())


def test_jupiter_client_over_http(monkeypatch):
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), MockJupiter)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        client = Jupiter(base_url=f"http://127.0.0.1:{httpd.server_port}", pause=0)
        assert client.quote("M", 1) == {"out_usd": 2.5, "hops": 2, "router": "okx"}
        assert client.quote("M", 2) is None
        assert client.quote("M", 4) is None
        with pytest.raises(JupiterError, match="Invalid inputMint"):
            client.quote("M", 5)
        with pytest.raises(JupiterError, match="HTTP 401"):
            client.quote("M", 3)
    finally:
        httpd.shutdown()
