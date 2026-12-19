# BondRun | Fixed-income cash desk

**Which bonds return cash next, and how much does lower reinvestment yield cost?**

A Python + SQL demo for a fixed-income investor. It shows 30-, 90-, and 365-day contractual cashflows, separates coupons from returned face value, ranks issuer maturity concentration, and stress-tests hypothetical reinvestment income. The ten USD positions and all issuer names are synthetic.

## Try it

Requires Python 3.10+; no packages, API key or external service.

    python3 bondrun.py
    # Windows: py -3 bondrun.py

Open http://127.0.0.1:8000. Change horizon and the signed interest-rate shock in basis points, then select **Run scenario**.

## Treasury benchmark

The dashboard shows the latest available published 10-year U.S. Treasury constant-maturity yield, observation date, and move versus the previous published observation. The source is the Federal Reserve Board H.15 series [DGS10 via FRED](https://fred.stlouisfed.org/series/DGS10). It is daily, not intraday; weekends, holidays, and publication lag are expected. The app checks on demand, at most every 15 minutes per server process. If the feed fails, it visibly labels the last value as cached. Run **python3 bondrun.py --offline** to use the explicitly dated offline sample with no network traffic. The Treasury benchmark is market context only and does not set short-term reinvestment rates or change the fixed portfolio date.

## Worked example

At the reproducible Dec 18, 2026 snapshot, the next 90 days return **$2,350,000** of face value across four bonds, with **$133,725** of coupons from all outstanding holdings. The largest maturing issuer, Cobalt Rail, accounts for **48.94%** of maturing face value.

At **−100 bps**, reinvesting $2.35M one percentage point below the assumed baseline lowers hypothetical annual income by **$23,500**, once all that principal is redeployed. This is not 90-day income, a bond price change, or portfolio P&L.

## Read the full source

1. **data/portfolio.csv** is the transparent input fixture.
2. **schema.sql** defines position and cashflow keys; **report.sql** builds the maturity ladder with an exclusive as-of date and inclusive cutoff.
3. **bondrun.py** validates and imports positions atomically, generates semiannual schedules, and serves the dashboard and JSON. The same position cannot double-count on replay. Money uses integer cents.
4. **test_bondrun.py** tests totals, boundaries, coupon dates, scenario math, import rollback, and HTTP. Run with: **python3 -m unittest -v**.

HTTP routes: **/** dashboard, **/api/snapshot?days=90&shock=-100** JSON, and **/healthz**.

## Run in a container

    docker build -t bondrun .
    docker run --rm -p 127.0.0.1:8000:8000 bondrun

This is local/private demo scaffolding, not an internet-facing production server. Assumes fixed-rate non-callable USD bullet bonds held at the snapshot, semiannual coupons, end-of-month anchoring where applicable, and full par repayment. No business-day adjustment, pricing, default, settlement, accrued interest, taxes or trading.
