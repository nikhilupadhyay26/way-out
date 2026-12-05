"""Minimal CoinGecko API client (standard library only)."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request

PLANS = {
    # plan: (base url, auth header, pool addresses per batch, seconds between calls)
    "pro": ("https://pro-api.coingecko.com/api/v3", "x-cg-pro-api-key", 50, 0.25),
    "demo": ("https://api.coingecko.com/api/v3", "x-cg-demo-api-key", 30, 2.2),
}


class CoinGeckoError(RuntimeError):
    pass


class CoinGecko:
    def __init__(self, api_key: str, plan: str = "pro", base_url: str | None = None,
                 pause: float | None = None, retries: int = 4, sleep=time.sleep):
        if plan not in PLANS:
            raise ValueError(f"unknown plan: {plan}")
        if not api_key:
            raise ValueError("a CoinGecko API key is required")
        base, header, batch, default_pause = PLANS[plan]
        self.base_url = (base_url or base).rstrip("/")
        self.auth_header = header
        self.batch_size = batch
        self.pause = default_pause if pause is None else pause
        self.retries = retries
        self._key = api_key
        self._sleep = sleep
        self.calls = 0

    def get(self, path: str, **params):
        url = self.base_url + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        request = urllib.request.Request(url, headers={
            self.auth_header: self._key,
            "accept": "application/json",
            "user-agent": "way-out/0.1",
        })
        for attempt in range(self.retries + 1):
            self._sleep(self.pause)
            self.calls += 1
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    return json.load(response)
            except urllib.error.HTTPError as error:
                retryable = error.code == 429 or error.code >= 500
                if not retryable or attempt == self.retries:
                    raise CoinGeckoError(f"HTTP {error.code} for {path}") from None
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
                if attempt == self.retries:
                    raise CoinGeckoError(f"request failed for {path}: {error}") from None
            self._sleep(2 ** attempt)

    # Market data ---------------------------------------------------------
    def solana_markets(self, page: int):
        return self.get("/coins/markets", vs_currency="usd", category="solana-ecosystem",
                        order="market_cap_desc", per_page=250, page=page)

    def coin_platforms(self):
        return self.get("/coins/list", include_platform="true")

    # Onchain data --------------------------------------------------------
    def token_pools(self, mint: str):
        return self.get(f"/onchain/networks/solana/tokens/{mint}/pools", page=1)

    def tokens(self, mints: list[str]):
        """Token details, used here for decimals."""
        return self.get(f"/onchain/networks/solana/tokens/multi/{','.join(mints)}")

    def pools_with_composition(self, addresses: list[str]):
        joined = ",".join(addresses)
        return self.get(f"/onchain/networks/solana/pools/multi/{joined}",
                        include_composition="true")
