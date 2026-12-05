# Way Out

Market cap is a paper number. Way Out shows how much SOL, USDC and USDT actually sits in the
direct DEX pools of long-tail Solana tokens, and checks it against Jupiter quotes for selling $10,000.

Built for the CoinGecko API x Superteam Long Tail hackathon (Analytics, Data and Media track).
Written during the build window, starting 5 December 2026, with an AI coding agent (Claude).

Live demo: <https://nikhilupadhyay26.github.io/way-out/>

![Headline figures from the 5 December 2026 run](docs/screenshot-headline.jpg)

| A $10,000 sale, quoted | Worst quotes first |
|---|---|
| ![Jupiter quote and pool estimate for one token](docs/screenshot-quote.jpg) | ![Table sorted by the $10,000 quote](docs/screenshot-worst-quotes.jpg) |

![A quote that came from a market maker is marked as such](docs/screenshot-maker-quote.jpg)

## What one run found

Snapshot taken 5 December 2026 at 14:28 UTC. The live page is set to refresh daily, so its numbers will move.

- 100 Solana-only tokens ranked below the top 100 were picked; 99 had a measurable direct pool.
- Their combined market cap was about $3.20B. Their direct pools held about $69.7M of SOL, USDC
  and USDT: 2.17 cents per dollar (median token: 1.89 cents).
- SOL, USDC and USDT made up 35% of reported pool liquidity, over the 89 tokens where every
  measured pool reported a reserve.
- 96 tokens got usable Jupiter quotes. For 14 of them a $10,000 sale either got no quote (1) or a
  rate more than 10% worse than a $100 sale (13).
- Swop showed a $59.6M market cap, $11,215 in direct pools and a $10,000 quote 42% worse than
  the $100 rate. Ozapay: $79.1M, $20,832 and 36% worse.
- Pool money is not the whole story. Grass had $36,358 in direct pools against a $193M market cap,
  yet $10,000 of it was quoted at $9,927 by a JupiterZ market maker.

That last point shaped the product. A pool-only model flagged 20 quoted tokens as unable to take a
$10,000 sale, and Jupiter quoted 7 of those within 10%. Of the 76 it passed, 1 failed on Jupiter.
So the page leads with quotes and shows the pool estimate as the weaker signal.

## Run it

Python 3.10 or newer. No packages needed to run; `pytest` to test.

    cp .env.example .env        # add your CoinGecko API key
    set -a; . ./.env; set +a
    python -m wayout.collect --limit 100
    python -m http.server -d web 8000

A full run with quotes takes about 10 minutes, mostly because Jupiter limits keyless requests.
`--no-quotes` skips them. The full run has been tried with a hackathon Analyst key (`pro` plan).

Without a key:

    python docs/live_check.py                # five real tokens, pool figures saved on 5 Dec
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
| `/onchain/networks/solana/tokens/multi/{addresses}` | Token decimals, needed to size a quote |

Without pool composition there is no money-in-pools figure: total reserve alone hides how lopsided
a pool is.

## How Solana is used

- Every liquidity figure is onchain Solana DEX pool data.
- Sale quotes come from Jupiter, the Solana swap aggregator (`/swap/v2/order` with no wallet
  attached). Nothing is swapped.
- The wallet check reads SPL and Token-2022 accounts with `getTokenAccountsByOwner`, or takes the
  address from a connected wallet. Read only, nothing is signed.
- It needs an RPC URL that allows this call from a browser. `api.mainnet-beta.solana.com` and
  `solana-rpc.publicnode.com` both refused it when tried on 5 December 2026.

## Method

- Universe: rank below 100, market cap at least $1M, Solana the only listed chain. Stablecoin-like
  coins are removed, as are names that mark a token as tokenized stock or pre-IPO exposure. That
  filter goes by name, so some issuer-backed assets may remain.
- Money in pools: the SOL, USDC or USDT side of each pool that pairs the token with one of them.
  An all-at-once sale into those pools cannot return more than this.
- Quotes: $100 and $10,000 of each token (sized at the CoinGecko price) quoted into USDC. The loss
  shown is how much worse the $10,000 rate is than the $100 rate. "Cannot sell" means no quote at
  size, or a loss above 10%. A token is left out of the count if even the $100 sale gets no quote,
  or comes back far from $100.
- Pool estimate: `proceeds = C * V / (C + V)` for cash `C` and paper value `V`. This assumes a
  constant-product pool, optimal routing and no fees.
- A pool without composition data is counted as unmeasured, never guessed. A token with some
  unmeasured pools (2 pools in the run above) may be understated.

## Limits

- Quotes are asked for without a wallet and nothing is executed, so they are indicative. A market
  maker's quote can change or be withdrawn; 33 of the 96 $10,000 quotes in the run above came from
  one.
- Quotes are a single moment. Each token is sized and sold on its own.
- Pool figures leave out exchange order books, pools against other tokens and pools beyond the
  first 20 listed.
- The pool estimate can be far off in either direction, as the comparison above shows.
- The wallet check has not yet been tried against a working RPC endpoint with a real wallet.
- Not financial advice.

[Powered by CoinGecko API. Data by CoinGecko API](https://www.coingecko.com/en/api)
