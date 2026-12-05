"""Replay figures read from CoinGecko's public endpoints on 2026-12-05 (about 18:30 IST)
through the real engine. Five tokens only: a format and sanity check, not the full run.

Source: api.coingecko.com /coins/markets (market data) and api.geckoterminal.com
/tokens/{mint}/pools plus /pools/multi?include_composition=true (pool rows, rounded to $1).
Each row: token_is_base, counter, dex, base_liq_usd, quote_liq_usd, reserve_usd, vol_24h
"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wayout.depth import HARD_MONEY, headline, summarize_token

TOKENS = [
 ("raydium","RAY","Raydium","4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R",118,1.004,271114513),
 ("kamino","KMNO","Kamino","KMNo3nJsBXfcpJTVhZcXLW7RmTwTt4GVFE7suUBo9sS",198,0.01883556,115696769),
 ("fartcoin","FARTCOIN","Fartcoin","9BB6NFEcjBCtnNLFko2FqVQBq8HHM13kCyYcdQbgpump",351,0.050757,50752613),
 ("moo-deng","MOODENG","Moo Deng","ED5nyyWEzpPPiWimP8vYm7sD7TD3LAt3Q3gRTWHzPJBY",621,0.02211753,21894942),
 ("peanut-the-squirrel","PNUT","Peanut the Squirrel","2qEHjDLDLbuBgRYvsxhc5D6uDWAivNFZGan56P1tpump",645,0.02067297,20669672),
]
POOLS = {
"RAY":[[1,"USDC","raydium",2447835,2449594,4897429,2786411],[1,"SOL","raydium-clmm",434383,623519,1057901,8108094],[1,"SOL","raydium",1334048,1331201,2665250,692695],[1,"USDT","raydium",600535,597556,1198092,646355],[1,"SOL","raydium-clmm",169939,112062,282001,107006],[1,"USDC","raydium-clmm",79990,53015,133005,61923],[1,"SOL","orca",27259,23943,51202,88939],[1,"USDC","raydium-clmm",9018,389,9408,87210],[1,"USDT","raydium-clmm",16310,17470,33780,13967],[1,"USDC","orca",5749,5725,11474,4357]],
"KMNO":[[1,"USDC","orca",1126417,68550,1194966,5383068],[1,"SOL","orca",27090,18727,45817,140958],[1,"SOL","meteora",733,18819,19552,47389],[1,"SOL","meteora",11089,12678,23767,7003],[1,"SOL","raydium-clmm",13434,488,13922,2235],[1,"SOL","orca",1371,805,2176,1627],[1,"SOL","meteora",124,264,387,4622],[1,"SOL","meteora",1675,222,1897,273],[1,"SOL","orca",615,565,1180,147],[1,"USDC","orca",1466,177,1643,41],[1,"USDC","meteora",2578,87,2665,19],[1,"SOL","orca",92,99,192,192]],
"FARTCOIN":[[1,"SOL","raydium",1607124,1610560,3217684,2799001],[1,"SOL","orca",350223,11109,363456,331647],[1,"SOL","orca",77163,8075,85238,26713],[1,"USDC","meteora",13471,520,13991,31371],[1,"SOL","meteora",36573,7034,43607,6577],[1,"SOL","meteora",8236,2271,10507,1782],[1,"SOL","pumpswap",1841,1850,3691,1235],[1,"SOL","raydium-clmm",4286,655,4941,827],[1,"SOL","meteora",1565,1381,2947,1223],[1,"USDC","orca",7222,1122,8344,273]],
"MOODENG":[[1,"SOL","raydium",715351,716737,1432088,403237],[1,"SOL","orca",3902,401,4303,28],[1,"USDC","orca",128,83,211,26],[1,"SOL","meteora",105,25,130,10],[1,"SOL","meteora",79,70,150,8],[1,"USDC","manifest",0,0,0,1169],[1,"SOL","meteora",924,1007,1931,0],[1,"SOL","orca",3,0,4,1]],
"PNUT":[[1,"SOL","raydium",780389,778515,1558904,488779],[1,"SOL","raydium-clmm",450,274,724,38],[1,"SOL","meteora",663,77,740,2],[1,"SOL","orca",37,348,385,1],[1,"USDC","manifest",0,0,0,252],[1,"SOL","meteora",16,15,31,2],[1,"SOL","pumpswap",9,9,18,1]],
}
NOTE = "Live check of 5 real tokens from CoinGecko public endpoints. Not the full run."

def build():
    out = []
    for cid, sym, name, mint, rank, price, cap in TOKENS:
        pools = [{"address": f"{sym}:{i}", "name": f"{sym} / {c}", "dex": dex, "counter": c,
                  "cash_usd": float(quote if is_base else base), "reserve_usd": float(res),
                  "volume_24h": float(vol)}
                 for i, (is_base, c, dex, base, quote, res, vol) in enumerate(POOLS[sym])]
        out.append(summarize_token({"id": cid, "symbol": sym, "name": name, "mint": mint,
                                    "rank": rank, "price_usd": price, "market_cap": cap}, pools))
    out.sort(key=lambda t: t["cents_per_dollar"])
    return {"generated_at": "2026-12-05T13:05:58+00:00", "sample": False, "note": NOTE,
            "source": "CoinGecko API", "headline": headline(out), "tokens": out, "failed": []}

if __name__ == "__main__":
    snap = build()
    Path(__file__).resolve().parents[1].joinpath("web/data/snapshot.json").write_text(json.dumps(snap, indent=1) + "\n")
    h = snap["headline"]
    print({k: (round(v, 3) if isinstance(v, float) else v) for k, v in h.items()})
    for t in snap["tokens"]:
        print(f"{t['symbol']:9} cap ${t['market_cap']/1e6:7.1f}M reported ${t['reported_liquidity_usd']:>11,.0f} cash ${t['cash_usd']:>11,.0f} "
              f"cash/reported {t['cash_share_of_reported']:.0%} cents {t['cents_per_dollar']:.2f} max10% ${t['max_sale_10pct_usd']:>10,.0f}")
