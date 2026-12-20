# Equity Lab: Stock Strategy Backtesting

## About (English)

**The problem:** Does a strategy that mixes technical and fundamental signals really beat the index after trading costs?

**What I built:** A Python research tool that backtests a monthly stock strategy on public prices (such as AAPL and MSFT), includes costs, and compares results with the benchmark across different periods.

**Tools:** Python, pandas, unittest

**Result:** 18 automated tests pass, and re-running gives exactly the same numbers. Research only, not investment advice.

**How to run:** See "Run" below.

> Built with the help of AI tools. I reviewed the code, ran the tests and checked the numbers myself.

---

## Details

### EQUITY LAB — reproducible monthly stock research

Python 3.10+ | offline historical research and optional SEC/Tiingo adapters.

## Run

Extract ZIP; open a terminal in `equity_lab`:

```bash
python -m pip install -r requirements.txt
python -m unittest -v test_engine
python main.py backtest
python main.py analyze --asof 2022-05-31
python main.py backtest --start 2019-12-31 --end 2022-05-31 --out results/late
```

The bundled data and precomputed outputs work without API keys. The dependency install requires network unless packages are already installed. Data and outputs use USD; no broker connection, no automated trading. `main.py` is the CLI, `engine.py` contains deterministic research rules, `sources.py` contains optional adapters, `test_engine.py` includes regression and causality checks. `make_snapshot.py` documents snapshot construction (requires a Matplotlib release that still bundles Stocks.csv; the snapshot is already included).

## Optional online data (not live integration tested)

Register at Tiingo, obtain an API token with EOD access, and set environment variables locally; do not commit secrets. SEC requires your actual name and contact email.

PowerShell:
```powershell
$env:TIINGO_TOKEN = "YOUR_TOKEN"
$env:SEC_USER_AGENT = "Your Name your-email@example.com"
python main.py download --tickers AAPL MSFT IBM --start 2015-01-01 --end 2025-12-31 --out online_data
python main.py backtest --data online_data --start 2017-12-31 --end 2025-12-31 --out results/online
```

Bash: use `export TIINGO_TOKEN='...'` and `export SEC_USER_AGENT='...'` instead. The download function writes raw responses for auditing. It refuses missing/misaligned daily sessions and missing months; it does not support IPO/delisting histories. Only use equities with complete histories over the chosen interval. This is a deliberate fail-closed limitation, NOT a survivorship-bias correction. The online benchmark is adjusted SPY (ETF proxy), whereas the bundled benchmark is rounded S&P 500 total return index data. Provider access tiers can change. No live call was successful in the execution environment (DNS/network unavailable). The SEC parsing logic was exercised against a fixture, not a live response. `download` uses current ticker-to-CIK mapping; historical identifiers need a separate source.

## Data provenance and temporal semantics

- `data/prices.csv`: Matplotlib `mpl-data/sample_data/Stocks.csv` (source comment: Yahoo Finance). Monthly AAPL and MSFT historical observations Jan 2016–May 2022, plus price-only S&P 500 series for reference (not used in the backtest). The original monthly date labels are first of month, but the index observations match month-end closes, e.g. Dec 2021 S&P 500 4766.18; relabeled to calendar month-end. All-empty marker rows removed, and incomplete June 2022 excluded. Stock prices appear distribution/split-adjusted; vendor metadata and historical corporate-action vintages were not independently verified. Prices are used only through ratios, not nominal dollar/share valuations. Source: https://github.com/matplotlib/matplotlib/blob/main/lib/matplotlib/mpl-data/sample_data/Stocks.csv (path may differ by version); https://finance.yahoo.com/.
- `data/fundamentals.csv`: as-reported annual 10-K values, USD, 2017–2021, manually transcribed from original filings. Each row links to its own filing. `available_date` is a deliberately conservative assumed disclosure cutoff (Aug 31 MSFT, Nov 30 AAPL) after the respective filings; it is not the official filing timestamp. Original current-year figures used rather than subsequent restated comparatives. Online adapter uses SEC `filed` and accession number; signal requires available date strictly before signal date. https://www.sec.gov/search-filings/edgar-application-programming-interfaces
- `data/benchmark.csv`: S&P 500 monthly total returns, rounded to 0.01 percentage point, transcribed from page 11 of Cetera chartbook (source: Cetera Investment Management, FactSet, Standard & Poor's, data as of 2024-08-31). https://cetera.com/files/market-insights/cimquarterly-chartbook2024q4.pdf#page=11. Used only for performance comparisons, not decision inputs.
- Optional source: https://www.tiingo.com/documentation/end-of-day ; https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data

## Model

1. At month-end t: margin = net income/revenue, ROA proxy = net income/end-year assets (not average assets), liabilities/assets. Quality = mean of clipped margin/0.25, ROA/0.15, (1-liabilities/assets)/0.5. No valuation ratios; this is quality analysis, not a fair-value model. No forward fill of unavailable/expired filings (460-day limit from fiscal period end).
2. Technical: trailing 6-month return, price / 10-month moving average - 1, 12-month annualized sample volatility. Technical score is average of clipped momentum/.25 and trend/.15. Combined eligibility: positive trend and momentum, positive margin/ROA, liabilities/assets below 0.90, quality >= .35, positive finite volatility. Combined score = equal mix of quality and technical score.
3. Allocate proportional to score / volatility; maximum 40% per position (at rebalancing); excess stays as cash. Reduce weights if sum(weight * asset vol) exceeds 15% (conservative covariance-free ex-ante bound, not a guarantee). Halve weights when previous observed drawdown >=15%. No leverage or shorting, cash return zero. No stop loss; month-end drawdown only.
4. Signal at close t, rebalance at close t+1, hold until t+2 close. The exact post-cost target weights at the execution close idealize fractional fills and sizing; order quantities are not modeled as submitted before the auction. No current execution close enters the target signal. Drifted weights may breach limits between rebalances. Trades charged 20 bps one way on actual traded notional (including entry and final liquidation), solved self-financing. Benchmark buys once and liquidates once, with same cost assumption; index is theoretical and not directly tradable. No tax, bid/ask variation, market impact, financing, currency costs, or cash interest; fee is a combined proxy, not a broker quote.
5. No fitted or optimized parameters. Periods split chronologically for robustness diagnostics, with independent $10k resets, not formal unseen OOS evidence. Rules and universe chosen retrospectively; thresholds uncalibrated. `equal` is deliberately fully invested, uncapped and rebalanced monthly, not risk-matched. Fundamental and technical variants use same risk controls but different gates/scores. Metrics include entry/exit fees, month-end drawdowns, annualized sample volatility, zero-risk-free Sharpe.

## Limits and release status

Research prototype, not production or investment advice. Historical sample covers only two surviving mega-cap technology companies and 53 monthly returns; severe selection/survivorship and sector concentration bias. No delisting, point-in-time universe, quote-level market data, corporate-action vintage history, liquidity, execution simulation, or independent market-data validation. Annual fundamentals are stale relative to quarterly reports, and industry accounting differences and restatements may limit comparability. No valuation, DCF, or bank-specific ratios. SEC tags may be incomplete/custom; missing or ambiguous values can exclude a stock. Online provider can revise data. Using ratios of adjusted prices avoids constant backward scaling effects but historical corrections still cannot be audited without vintages. The unit tests establish causality of implemented calculations under supplied inputs, not provenance of every observation. Before relying on results, use a point-in-time universe including delisted assets, certified total-return data, filing acceptance times, independent unseen period, sector diversification, quarterly and valuation features, and realistic execution data.

Outputs: `results/full`, `early`, `late` each include metrics, cost sensitivity, monthly NAV, orders, factor features, comparison CSV, equity curve PNG, JSON data hashes/config. `results/test_log.txt` records actual local tests. See `RESULTS_AR.md` for Arabic interpretation.
