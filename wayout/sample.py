"""Invented tokens in the documented API response shape. NOT real market data."""

from .depth import HARD_MONEY

_USDC = next(m for m, s in HARD_MONEY.items() if s == "USDC")
_SOL = next(m for m, s in HARD_MONEY.items() if s == "SOL")

# id, symbol, market cap, price, [cash held by each pool]
_TOKENS = [
    ("sample-alpha", "ALPHA", 48_000_000, 0.048, [310_000, 90_000]),
    ("sample-bravo", "BRAVO", 22_000_000, 0.22, [41_000]),
    ("sample-cedar", "CEDAR", 9_500_000, 0.0095, [620_000, 140_000, 15_000]),
    ("sample-delta", "DELTA", 71_000_000, 1.42, [55_000, 12_000]),
    ("sample-ember", "EMBER", 4_100_000, 0.0041, [380_000]),
    ("sample-fjord", "FJORD", 15_000_000, 0.15, []),
]


def mint_for(coin_id: str) -> str:
    return "Mint" + coin_id.replace("-", "")


class SampleClient:
    batch_size = 50

    def solana_markets(self, page):
        if page > 1:
            return []
        return [{"id": cid, "symbol": sym.lower(), "name": f"Sample {sym.title()}",
                 "market_cap_rank": 200 + i, "market_cap": cap, "current_price": price,
                 "price_change_percentage_24h": 3.0, "total_volume": cap * 0.04}
                for i, (cid, sym, cap, price, _) in enumerate(_TOKENS)]

    def coin_platforms(self):
        return [{"id": cid, "platforms": {"solana": mint_for(cid)}} for cid, *_ in _TOKENS]

    def token_pools(self, mint):
        for cid, sym, _, _, pools in _TOKENS:
            if mint_for(cid) == mint:
                return {"data": [self._pool(sym, i, mint) for i in range(len(pools))]}
        return {"data": []}

    def tokens(self, mints):
        return {"data": [{"attributes": {"address": m, "decimals": 6}} for m in mints]}

    def pools_with_composition(self, addresses):
        data = []
        for address in addresses:
            sym, index = address.split(":")
            cid, _, _, _, pools = next(t for t in _TOKENS if t[1] == sym)
            pool = self._pool(sym, int(index), mint_for(cid))
            pool["attributes"]["base_token_liquidity_usd"] = str(pools[int(index)] * 1.1)
            pool["attributes"]["quote_token_liquidity_usd"] = str(pools[int(index)])
            pool["attributes"]["reserve_in_usd"] = str(pools[int(index)] * 2.1)
            data.append(pool)
        return {"data": data}

    @staticmethod
    def _pool(symbol, index, mint):
        counter = _SOL if index % 2 == 0 else _USDC
        return {
            "attributes": {"address": f"{symbol}:{index}",
                           "name": f"{symbol} / {HARD_MONEY[counter]}",
                           "volume_usd": {"h24": "12000"}},
            "relationships": {
                "base_token": {"data": {"id": f"solana_{mint}"}},
                "quote_token": {"data": {"id": f"solana_{counter}"}},
                "dex": {"data": {"id": "sample-dex"}},
            },
        }


class SampleQuoter:
    """Invented swap quotes: each sample token sells into twice its direct pool money."""

    def quote(self, mint, amount_raw):
        for cid, _, _, price, pools in _TOKENS:
            if mint_for(cid) == mint:
                if not pools:
                    return None
                value, depth = amount_raw / 1e6 * price, 2 * sum(pools)
                return {"out_usd": depth * value / (depth + value), "hops": 2,
                        "router": "jupiterz" if cid == "sample-delta" else "metis"}
        return None
