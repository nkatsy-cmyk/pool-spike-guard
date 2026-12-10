# Pool Spike Guard

[Try the public replay demo](https://pool-spike-guard.aloftanchor16.chatgpt.site) using synthetic examples. Live mode runs from source with your own CoinGecko key.

A read-only check for a bot's prospective new entries on Solana. **Did the token move across markets, or did one shallow pool move on its own?** This repo never signs, submits, or cancels an order. It does not change exits or connect to a wallet.

## Reproduce

Python 3.9+, no packages required. Open `demo.html` in a browser to see the cases without installing anything.

```sh
python3 -m unittest -v
python3 guard.py --case isolated
python3 guard.py --case corroborated
python3 guard.py --case missing
python3 guard.py --case disagreement
python3 guard.py --live --target 58oQChx4yWmvKdwLLZzBi4ChoCc2fqCUWBkwMihLYQo2
# Or specify a Solana token mint and the pool your bot actually observes:
python3 guard.py --live --mint YOUR_SOLANA_MINT --target POOL_ADDRESS
```

Without a key, live mode uses [CoinGecko's GeckoTerminal public API](https://api.geckoterminal.com/docs/index.html). To test against [CoinGecko's Onchain endpoints](https://www.coingecko.com/en/api/ohlc-data), use the local environment variable `CG_PRO_KEY` for Analyst/Pro or `CG_DEMO_KEY` for a Demo key (endpoint permissions vary). Never add secrets to the repo. Live and synthetic evidence are always explicitly labeled.

## How CoinGecko API is used

The live dashboard checks Solana SOL/USDC by fetching pool metadata and minute candles from the CoinGecko Analyst API. Open the dashboard, then click **Live SOL / USDC**. The app uses the Analyst key on the server only.

```sh
python3 make_demo.py
python3 serve.py --ask-key  # paste the key at the hidden prompt
# Open http://127.0.0.1:8765
```

The service binds to loopback and keeps only one short-lived result in memory; no test key or live data is bundled. If the API is unavailable, the dashboard says so and clears the previous live chart instead of switching to synthetic data. Open `demo.html` directly for completely offline examples. The CLI can also query GeckoTerminal without a key.

## How Solana is used

The selected execution pool is Raydium SOL/USDC. The detector checks the same Solana token mints and aligned OHLCV windows in other DEX families, such as Orca and Meteora. It is not a wallet or an execution engine.

## Decision logic

One closed one-minute candle is used as the end of the window (one extra minute is allowed for ingestion), and the candle exactly three minutes earlier is its starting point. No stale fill-forward. Fetch token-oriented USD prices (base or quote as appropriate for the selected token). Reference pools must be on at least two other DEX families and share the target’s configured counter-token (canonical Solana USDC by default), have at least $100k in reported reserves, and have real candles at both timestamps. The default illustrative target is the smallest reserve in the API's first page; production consumers would supply their actual execution pool.

- **ISOLATED_SPIKE**: shallow pool moved ≥2%, at least two references moved ≤0.6% each, gap from reference median ≥1.5 percentage points. Flag the new entry for review.
- **CORROBORATED**: at least two reference pools moved the same way, within 1.5 percentage points of the target return. Corroboration is not an entry signal.
- **DIVERGENCE**: the target moved but the references do not agree clearly. Do not label it manipulation, and do not infer a direction from their median alone.
- **NO_SPIKE**: the target did not cross the configured threshold.
- **INSUFFICIENT_DATA**: a missing target candle or fewer than two comparable reference returns. Missing data is not zero return.

## Evidence and limits

Defaults are demo policy, not fitted thresholds or a profitability claim. USD reserves are an API snapshot, not executable size at a given spread. DEX diversity doesn't guarantee independent liquidity. Provider ingestion delays, paired-token moves, and real differences in market microstructure can all produce divergence. Keep this as an advisory alongside actual execution data, not a trading rule. A single observation is not a backtest.

**Data attribution:** CoinGecko / GeckoTerminal for live Solana pool metadata and OHLCV. Offline values are synthetic and are not represented as market observations.

## What the judge should see

All three screenshots below are synthetic scenarios running the same detector as live mode. They are not backtests or evidence of profit.

![Isolated synthetic spike](docs/isolated.png)
![Corroborated synthetic move](docs/corroborated.png)
![Missing synthetic reference](docs/missing.png)
