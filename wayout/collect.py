"""Build the snapshot the web page reads.

    COINGECKO_API_KEY=... python -m wayout.collect --limit 100
    python -m wayout.collect --sample        # invented data, for UI work
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from .coingecko import CoinGecko, CoinGeckoError
from .depth import HARD_MONEY, headline, summarize_token, to_float


def is_stable_like(coin: dict) -> bool:
    price = to_float(coin.get("current_price"))
    change = to_float(coin.get("price_change_percentage_24h")) or 0.0
    if "usd" in (coin.get("symbol") or "").lower():
        return True
    return price is not None and abs(price - 1) < 0.02 and abs(change) < 0.5


def solana_native_mint(platforms: dict | None) -> str | None:
    """Return the mint only if Solana is the token's sole listed chain.

    A bridged token's market cap covers every chain, so comparing it with
    Solana-only pools would be unfair.
    """
    live = {chain: addr for chain, addr in (platforms or {}).items() if chain and addr}
    return live["solana"] if set(live) == {"solana"} else None


def pick_candidates(markets: list[dict], coin_list: list[dict], *, min_rank: int,
                    min_cap: float, limit: int) -> list[dict]:
    platforms = {c["id"]: c.get("platforms") for c in coin_list}
    picked = []
    for coin in markets:
        rank = coin.get("market_cap_rank")
        cap = to_float(coin.get("market_cap"))
        price = to_float(coin.get("current_price"))
        mint = solana_native_mint(platforms.get(coin.get("id")))
        if not (rank and rank > min_rank and cap and cap >= min_cap and price and mint):
            continue
        if mint in HARD_MONEY or is_stable_like(coin):
            continue
        picked.append({
            "id": coin["id"], "symbol": (coin.get("symbol") or "").upper(),
            "name": coin.get("name") or coin["id"], "mint": mint, "rank": rank,
            "price_usd": price, "market_cap": cap,
            "volume_24h": to_float(coin.get("total_volume")),
        })
        if len(picked) >= limit:
            break
    return picked


def _related_mint(pool: dict, side: str) -> str:
    data = ((pool.get("relationships") or {}).get(side) or {}).get("data") or {}
    return str(data.get("id", "")).removeprefix("solana_")


def cash_pools(response: dict, mint: str) -> list[dict]:
    """Pools in the response that pair `mint` against SOL, USDC or USDT."""
    found = []
    for pool in (response or {}).get("data") or []:
        base, quote = _related_mint(pool, "base_token"), _related_mint(pool, "quote_token")
        if base == mint and quote in HARD_MONEY:
            counter, cash_side = quote, "quote"
        elif quote == mint and base in HARD_MONEY:
            counter, cash_side = base, "base"
        else:
            continue
        attrs = pool.get("attributes") or {}
        dex = ((pool.get("relationships") or {}).get("dex") or {}).get("data") or {}
        found.append({
            "address": attrs.get("address"), "name": attrs.get("name"),
            "dex": dex.get("id"), "counter": HARD_MONEY[counter],
            "cash_side": cash_side, "cash_usd": None,
            "volume_24h": to_float((attrs.get("volume_usd") or {}).get("h24")),
        })
    return [p for p in found if p["address"]]


def apply_composition(pools: list[dict], response: dict) -> None:
    by_address = {}
    for pool in (response or {}).get("data") or []:
        attrs = pool.get("attributes") or {}
        by_address[attrs.get("address")] = attrs
    for pool in pools:
        attrs = by_address.get(pool["address"])
        if attrs is None:
            continue
        value = to_float(attrs.get(f"{pool['cash_side']}_token_liquidity_usd"))
        if value is not None and value >= 0:
            pool["cash_usd"] = value
            pool["reserve_usd"] = to_float(attrs.get("reserve_in_usd"))


def measure(client, token: dict) -> dict:
    pools = cash_pools(client.token_pools(token["mint"]), token["mint"])
    size = client.batch_size
    for start in range(0, len(pools), size):
        batch = pools[start:start + size]
        apply_composition(batch, client.pools_with_composition([p["address"] for p in batch]))
    for pool in pools:
        pool.pop("cash_side")
    return summarize_token(token, pools)


def build_snapshot(client, *, limit=100, pages=3, min_rank=100, min_cap=1_000_000,
                   sample=False, log=lambda message: None) -> dict:
    markets = []
    for page in range(1, pages + 1):
        chunk = client.solana_markets(page)
        if not chunk:
            break
        markets.extend(chunk)
    candidates = pick_candidates(markets, client.coin_platforms(), min_rank=min_rank,
                                 min_cap=min_cap, limit=limit)
    tokens, failed = [], []
    for index, token in enumerate(candidates, 1):
        try:
            tokens.append(measure(client, token))
            log(f"{index}/{len(candidates)} {token['symbol']}")
        except CoinGeckoError as error:
            failed.append({"symbol": token["symbol"], "reason": str(error)})
            log(f"{index}/{len(candidates)} {token['symbol']} FAILED {error}")
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sample": sample,
        "source": "CoinGecko API",
        "filters": {"min_rank": min_rank, "min_market_cap_usd": min_cap,
                    "solana_only": True, "pools_scanned_per_token": 20},
        "headline": headline(tokens),
        "tokens": sorted(tokens, key=lambda t: (t["cents_per_dollar"] is None,
                                                t["cents_per_dollar"] or 0)),
        "failed": failed,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--pages", type=int, default=3)
    parser.add_argument("--min-cap", type=float, default=1_000_000)
    parser.add_argument("--out", default="web/data/snapshot.json")
    parser.add_argument("--sample", action="store_true")
    args = parser.parse_args(argv)

    if args.sample:
        from .sample import SampleClient
        client = SampleClient()
    else:
        key = os.environ.get("COINGECKO_API_KEY", "")
        if not key:
            print("Set COINGECKO_API_KEY (see .env.example) or use --sample.", file=sys.stderr)
            return 2
        client = CoinGecko(key, plan=os.environ.get("COINGECKO_PLAN", "pro"),
                           base_url=os.environ.get("COINGECKO_BASE_URL") or None)

    snapshot = build_snapshot(client, limit=args.limit, pages=args.pages,
                              min_cap=args.min_cap, sample=args.sample,
                              log=lambda m: print(m, file=sys.stderr))
    measured = snapshot["headline"]["tokens_measured"]
    if measured == 0:
        print("No token could be measured; keeping the old snapshot.", file=sys.stderr)
        return 1
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(snapshot, indent=1) + "\n")
    print(f"Wrote {out}: {measured} tokens measured, {len(snapshot['failed'])} failed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
