"""Swap quotes from Jupiter. Read only: a quote is requested, nothing is swapped.

For each token we ask what $100 and what $10,000 of it would fetch in USDC.
Comparing the two gives the cost of selling size. The order endpoint chooses
among Jupiter's routers, including JupiterZ market-maker quotes. With no wallet
attached the answer is a quote only, so treat it as indicative.

The older /swap/v1/quote endpoint is deliberately not used: on 5 December 2026 it
quoted far worse fills than Jupiter's order routing for several tokens.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

BASE_URL = "https://api.jup.ag"
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
USDC_DECIMALS = 6
PROBE_USD = 100
SALE_USD = 10_000
MAX_LOSS_PCT = 10.0
NO_ROUTE = re.compile(r"no.?routes?|could.?not.?find|not.?tradable|insufficient liquidity|failed to get quotes", re.I)


class JupiterError(RuntimeError):
    pass


class Jupiter:
    def __init__(self, base_url: str | None = None, api_key: str | None = None,
                 pause: float = 2.1, retries: int = 3, sleep=time.sleep):
        # Without a key Jupiter allows 0.5 requests per second.
        self.base_url = (base_url or BASE_URL).rstrip("/")
        self.pause = pause
        self.retries = retries
        self._key = api_key
        self._sleep = sleep

    def quote(self, mint: str, amount_raw: int) -> dict | None:
        """USDC quoted for `amount_raw` base units, or None if Jupiter offers nothing."""
        query = urllib.parse.urlencode({"inputMint": mint, "outputMint": USDC,
                                        "amount": amount_raw})
        headers = {"accept": "application/json", "user-agent": "way-out/0.1"}
        if self._key:
            headers["x-api-key"] = self._key
        request = urllib.request.Request(f"{self.base_url}/swap/v2/order?{query}", headers=headers)
        for attempt in range(self.retries + 1):
            self._sleep(self.pause)
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    body = json.load(response)
                out = int(body.get("outAmount") or 0)
                if out <= 0:
                    if NO_ROUTE.search(_reason(body)):
                        return None
                    raise JupiterError(f"no amount in reply: {_reason(body)[:120]}")
                return {"out_usd": out / 10 ** USDC_DECIMALS,
                        "hops": len(body.get("routePlan") or []),
                        "router": body.get("router")}
            except urllib.error.HTTPError as error:
                try:
                    reason = _reason(json.load(error))
                except ValueError:
                    reason = ""
                if error.code in (400, 404) and NO_ROUTE.search(reason):
                    return None
                retryable = error.code == 429 or error.code >= 500
                if not retryable or attempt == self.retries:
                    raise JupiterError(f"HTTP {error.code} {reason[:120]}".strip()) from None
            except (urllib.error.URLError, TimeoutError, ValueError) as error:
                if attempt == self.retries:
                    raise JupiterError(f"quote failed: {error}") from None
            self._sleep(5 * (attempt + 1))


def _reason(body) -> str:
    if not isinstance(body, dict):
        return ""
    return " ".join(str(body[k]) for k in ("errorCode", "error", "errorMessage") if body.get(k))


def check_sale(quoter, token: dict) -> dict:
    """Quote a small and a $10,000 sale of one token.

    status: ok, no_route_at_size, no_quote (not even the small sale),
    price_mismatch (small quote far from the CoinGecko price) or unchecked.
    """
    decimals, price = token.get("decimals"), token.get("price_usd")
    if decimals is None or not price:
        return {"status": "unchecked"}
    raw = lambda value: int(value / price * 10 ** decimals)
    probe = quoter.quote(token["mint"], raw(PROBE_USD))
    if probe is None:
        return {"status": "no_quote"}
    if not 0.5 * PROBE_USD <= probe["out_usd"] <= 1.5 * PROBE_USD:
        return {"status": "price_mismatch", "probe_out_usd": probe["out_usd"]}
    sale = quoter.quote(token["mint"], raw(SALE_USD))
    if sale is None:
        return {"status": "no_route_at_size", "probe_out_usd": probe["out_usd"]}
    expected = probe["out_usd"] * (SALE_USD / PROBE_USD)
    return {"status": "ok", "probe_out_usd": probe["out_usd"], "sale_out_usd": sale["out_usd"],
            "loss_pct": max(0.0, (1 - sale["out_usd"] / expected) * 100), "hops": sale["hops"],
            "router": sale.get("router")}


def cannot_sell(check: dict | None) -> bool | None:
    """True or False when the quotes answer the question, None when they do not."""
    status = (check or {}).get("status")
    if status == "no_route_at_size":
        return True
    if status == "ok":
        return check["loss_pct"] > MAX_LOSS_PCT
    return None
