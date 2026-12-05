# Way Out

Market cap is a paper number. Way Out shows how much SOL, USDC and USDT actually sits in the
direct DEX pools of long-tail Solana tokens, and checks it against Jupiter quotes for selling $10,000.

Built for the CoinGecko API x Superteam Long Tail hackathon (Analytics, Data and Media track).
Written during the build window, starting 5 December 2026, with an AI coding agent (Claude).

![Way Out with a five-token live check](docs/screenshot-live-check.png)

Live demo: <https://nikhilupadhyay26.github.io/way-out/>

## Status

The page currently shows a **five-token live check** read from CoinGecko's public endpoints on
5 December 2026. The full run with an API key has not been done yet.

## Run it

Python 3.10 or newer. No packages needed to run; `pytest` to test.

    cp .env.example .env        # add your CoinGecko API key
    set -a; . ./.env; set +a
    python -m wayout.collect --limit 100
    python -m http.server -d web 8000

Without a key:

    python docs/live_check.py                # five real tokens, figures saved on 5 Dec
    python -m wayout.collect --sample        # invented tokens, clearly labelled
    python -m pytest -q

To publish: set Pages to "GitHub Actions" and run the workflow. With the repository secret
`COINGECKO_API_KEY` it collects fresh data daily; without it, the committed snapshot is published.

## How CoinGecko API is used

| Endpoint | Used for |
|---|---|
| `/coins/markets?category=solana-ecosystem` | Market cap, rank, price |
| `/coins/list?include_platform=true` | Solana mint; drops tokens listed on other chains too |
| `/onchain/networks/solana/tokens/{mint}/pools` | The token's top pools (first page, 20) |
| `/onchain/networks/solana/pools/multi/{addresses}?include_composition=true` | Dollar value on each side of each pool |

Without pool composition there is no product: total reserve alone hides how lopsided a pool is.

## How Solana is used

- Every liquidity figure is onchain Solana DEX pool data.
- The wallet check reads SPL and Token-2022 accounts with `getTokenAccountsByOwner`, or takes the
  address from a connected wallet. Read only, nothing is signed.
- It needs an RPC URL that allows this call from a browser. `api.mainnet-beta.solana.com` and
  `solana-rpc.publicnode.com` both refused it when tried on 5 December 2026.

## Method

- Universe: rank below 100, market cap at least $1M, Solana the only listed chain, stablecoin-like
  coins removed.
- Cash: the SOL, USDC or USDT side of each pool that pairs the token with one of them.
  An all-at-once sale into those pools cannot return more than this.
- Sale estimate: `proceeds = C * V / (C + V)` for cash `C` and paper value `V`. This assumes a
  constant-product pool, optimal routing and no fees.
- A pool without composition data is counted as unmeasured, never guessed.

## Limits

Exchange order books, market-maker quotes, pools against other tokens and pools beyond the first 20
are not counted. Concentrated-liquidity pools can fill better or worse than the estimate. The sale
estimates have not been compared with executable swap quotes. Not financial advice.

[Powered by CoinGecko API. Data by CoinGecko API](https://www.coingecko.com/en/api)
