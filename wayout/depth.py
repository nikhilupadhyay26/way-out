"""Pure maths. No network, no I/O.

"Cash" means the SOL, USDC or USDT sitting on the other side of a token's DEX
pools. For ordinary AMM pools you cannot pull out more than that by selling,
however large the paper value of your bag is.
"""

from __future__ import annotations

from statistics import median

from .jupiter import cannot_sell

# Mints we treat as real money on the other side of a pool.
HARD_MONEY = {
    "So11111111111111111111111111111111111111112": "SOL",
    "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v": "USDC",
    "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB": "USDT",
}


def to_float(value):
    """CoinGecko returns many numbers as strings, and some as null."""
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def estimate_proceeds(paper_usd: float, cash_usd: float) -> float:
    """Rough proceeds from selling a bag worth `paper_usd` at the current price.

    Constant-product assumption (x * y = k), fees ignored, optimal routing
    across pools. Never exceeds `cash_usd`. Concentrated-liquidity pools can
    fill better or worse than this.
    """
    if paper_usd <= 0 or cash_usd <= 0:
        return 0.0
    return cash_usd * paper_usd / (cash_usd + paper_usd)


def max_sale_for_impact(cash_usd: float, impact: float) -> float:
    """Largest bag (paper USD) sellable while losing at most `impact` (0-1)."""
    if not 0 < impact < 1:
        raise ValueError("impact must be between 0 and 1")
    return max(cash_usd, 0.0) * impact / (1 - impact)


def summarize_token(token: dict, pools: list[dict]) -> dict:
    """Combine market data with measured pools.

    Each pool is {address, name, dex, counter, cash_usd, reserve_usd, volume_24h}.
    `cash_usd` is None when the API gave no composition, and such pools are
    counted as unmeasured instead of being guessed.
    """
    measured = [p for p in pools if p.get("cash_usd") is not None]
    cash = sum(p["cash_usd"] for p in measured)
    market_cap = token["market_cap"]
    biggest = max((p["cash_usd"] for p in measured), default=0.0)

    if not pools:
        status = "no_cash_pool"
    elif not measured:
        status = "unmeasured"
    else:
        status = "ok"

    ok = status == "ok"
    reserves = [p.get("reserve_usd") for p in measured]
    reported = sum(reserves) if ok and all(r is not None for r in reserves) else None
    return {
        **token,
        "status": status,
        "cash_usd": cash if ok else None,
        "reported_liquidity_usd": reported,
        "cash_share_of_reported": cash / reported if reported else None,
        "cents_per_dollar": (cash / market_cap * 100) if ok and market_cap else None,
        "max_sale_10pct_usd": max_sale_for_impact(cash, 0.10) if ok else None,
        "sell_10k_proceeds_usd": estimate_proceeds(10_000, cash) if ok else None,
        "biggest_pool_share": (biggest / cash) if ok and cash > 0 else None,
        "pools_measured": len(measured),
        "pools_unmeasured": len(pools) - len(measured),
        "pools": sorted(measured, key=lambda p: p["cash_usd"], reverse=True)[:5],
    }


def headline(tokens: list[dict]) -> dict:
    """Aggregate only the tokens we could actually measure."""
    ok = [t for t in tokens if t["status"] == "ok" and t["market_cap"]]
    if not ok:
        return {"tokens_measured": 0}
    total_cap = sum(t["market_cap"] for t in ok)
    total_cash = sum(t["cash_usd"] for t in ok)
    thin = [t for t in ok if t["max_sale_10pct_usd"] < 10_000]
    both = [t for t in ok if t["reported_liquidity_usd"]]
    reported = sum(t["reported_liquidity_usd"] for t in both)
    return {
        **quote_summary(tokens),
        "tokens_measured": len(ok),
        "total_market_cap_usd": total_cap,
        "total_cash_usd": total_cash,
        "total_reported_liquidity_usd": reported or None,
        "cash_share_of_reported": sum(t["cash_usd"] for t in both) / reported if reported else None,
        "cents_per_dollar": total_cash / total_cap * 100,
        "median_cents_per_dollar": median(t["cents_per_dollar"] for t in ok),
        "tokens_cannot_absorb_10k": len(thin),
        "share_cannot_absorb_10k": len(thin) / len(ok),
    }


def quote_summary(tokens: list[dict]) -> dict:
    """How the $10,000 swap quotes turned out, and where the pool estimate disagreed."""
    if not any("quote" in t for t in tokens):
        return {}
    pairs = [(t, cannot_sell(t.get("quote"))) for t in tokens]
    checked = [(t, fails) for t, fails in pairs if fails is not None]
    flagged = [(t, fails) for t, fails in checked
               if t["status"] == "ok" and t["max_sale_10pct_usd"] < 10_000]
    passed = [(t, fails) for t, fails in checked
              if t["status"] == "ok" and t["max_sale_10pct_usd"] >= 10_000]
    return {
        "quotes_checked": len(checked),
        "quotes_cannot_sell_10k": sum(fails for _, fails in checked),
        "quotes_no_route_at_size": sum(t["quote"]["status"] == "no_route_at_size"
                                       for t, _ in checked),
        "quotes_won_by_market_maker": sum(t["quote"].get("router") == "jupiterz"
                                          for t, _ in checked),
        "pool_flagged_checked": len(flagged),
        "pool_flagged_but_sellable": sum(not fails for _, fails in flagged),
        "pool_passed_checked": len(passed),
        "pool_passed_but_cannot": sum(fails for _, fails in passed),
    }
