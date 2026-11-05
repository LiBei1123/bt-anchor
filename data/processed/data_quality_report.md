# Data quality report

Raw download: 2026-11-05T13:35:37Z (requested 2018-01-01 .. 2026-10-30)

- **BTC**: Binance spot klines BTCUSDT 1d (UTC candles), USDT, file `BTC_binance_BTCUSDT_1d.csv`
- **ETH**: Binance spot klines ETHUSDT 1d (UTC candles), USDT, file `ETH_binance_ETHUSDT_1d.csv`
- **QQQ**: Yahoo Finance QQQ daily via yahoo v8 chart API, USD, file `QQQ_yahoo_1d.csv`
- **SPY**: Yahoo Finance SPY daily via yahoo v8 chart API, USD, file `SPY_yahoo_1d.csv`

## 1. Cleaning
- BTC: 3225 raw rows -> 3225 clean rows, 2018-01-01 .. 2026-10-30
- ETH: 3225 raw rows -> 3225 clean rows, 2018-01-01 .. 2026-10-30
- SPY: 2220 raw rows -> 2220 clean rows, 2018-01-02 .. 2026-10-30
- QQQ: 2220 raw rows -> 2220 clean rows, 2018-01-02 .. 2026-10-30

## 2. Gaps
- BTC: 0 missing calendar days
- ETH: 0 missing calendar days
- SPY vs QQQ: 0 dates present in only one of them
- SPY: 0 gaps > 4 calendar days
- QQQ: 0 gaps > 4 calendar days

## 3. Outliers (flag only)
- BTC: 1 daily |log return| > 40% (FLAGGED, not removed — check they are real): 2020-03-12 (-50.3%)
- ETH: 1 daily |log return| > 50% (FLAGGED, not removed — check they are real): 2020-03-12 (-59.1%)
- SPY: no daily |log return| > 12%
- QQQ: no daily |log return| > 15%

## 4. ETF dividend/split adjustment
- SPY: adjusted by adj_close/close (factor 0.8757 at start -> 1.0000 at end); 35 dividend days, 0 split days
- QQQ: adjusted by adj_close/close (factor 0.9458 at start -> 1.0000 at end); 35 dividend days, 0 split days

## 5. Alignment
- trading calendar: 2220 NYSE sessions 2018-01-02 .. 2026-10-30
- BTC: 0 trading days forward-filled
- ETH: 0 trading days forward-filled
- SPY: 0 trading days forward-filled
- QQQ: 0 trading days forward-filled

## 6. Output
- prices_aligned_long.csv: 8880 rows (2220 days x 4 assets)
- close_aligned_wide.csv: 2220 rows
- crypto_native_long.csv: 6450 rows
