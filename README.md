# Dhan Stock Selection Terminal

Python + Streamlit stock scanner for NSE cash equities using three signal engines adapted from the Pine Script supplied in this chat.

## Engines

1. **HA Engulfing + EMA 3/30 + targets** — regular OHLC engulfing with optional strict-body mode and EMA 3/30 filter.
2. **Order Flow Absorption Pro V7** — high-volume absorption, estimated delta, synthetic diagonal-stack proxy and liquidity sweep.
3. **Trend Stress Quant + HA Engulfing** — illiquidity stress z-score, 50 EMA trend regime, Heikin-Ashi engulfing and optional 200 EMA filter.

The dashboard combines the three directional engines. It prints BUY or SELL only when at least two engines agree; otherwise WAIT. All calculations use completed historical candles fetched from Dhan. It does not place orders.

## Important fidelity note

The submitted Order Flow Pine Script estimates buy/sell volume from candle close location and derives diagonal imbalance from a synthetic candle-price ladder. It does **not** contain exchange-provided bid/ask volume-at-price. This Python version deliberately labels those outputs as estimates/proxies. It must not be described as a true bid × ask footprint or actual aggressor delta.

The TSQ source uses `ta.tr(true) / volume`, log impact and a rolling z-score. The Python port follows that design with a 20-period default statistical window and 2-sigma threshold. The regression channel drawings are omitted from the stock-ranking engine; they are chart overlays, not directional vote conditions in the supplied source.

## Setup

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
streamlit run app.py
```

## Dhan credentials

For local testing, enter Client ID and Access Token in the sidebar. For Streamlit Community Cloud, add these under **App → Settings → Secrets**:

```toml
DHAN_CLIENT_ID = "..."
DHAN_ACCESS_TOKEN = "..."
```

Do not commit credentials. Dhan Data APIs require an active Data API subscription. Check your account's DhanHQ API entitlement and current rate limits before scanning a large universe.

## Instrument master

Download the latest Dhan API scrip-master CSV from Dhan's official API documentation/resources and upload it in the sidebar. The scanner resolves NSE cash equity symbols to security IDs. It intentionally does not hardcode security IDs because the master can change. If you prefer, place the current CSV at `data/api-scrip-master.csv`.

## Timeframes

Dhan's intraday endpoint supports 1, 5, 15, 25 and 60-minute candles. The dashboard offers 1m, 5m and 15m directly. The 3m option is resampled from 1m candles in Python. Do not compare resampled 3m bars with Dhan native 3m bars; there is no native 3m interval in the documented endpoint.

## Strategy / risk notes

- Entry = close of the latest completed signal candle.
- Order-flow style stop = signal candle low/high with 0.15 ATR buffer.
- Targets = 1R / 2R / 3R.
- The three scripts have different original assumptions. This implementation standardizes the trade-level output for ranking; it is not a byte-for-byte TradingView parity engine.
- The app uses manual execution only. It does not submit, modify or cancel orders.
- Historical API candles may include a currently forming candle; the scanner drops the last candle if its timestamp is still inside the current interval.

## Deployment

1. Push this folder to a GitHub repository.
2. In Streamlit Community Cloud, create an app from that repo and select `app.py`.
3. Add the two Dhan secrets in Streamlit Settings → Secrets.
4. Upload the latest Dhan scrip-master CSV when prompted.
5. Scan a small watchlist first; then expand gradually to respect API rate limits.

## Disclaimer

This is a research and screening tool, not investment advice. A BUY/SELL label is a heuristic signal alignment, not a probability of profit or guarantee. Validate with liquidity, spreads, news, corporate actions, slippage, position sizing and independent testing.


## V2 configuration

- Universe: NIFTY 500 constituents (upload a current constituents CSV) mapped against the current Dhan scrip master.
- Style: intraday.
- Timeframes: 1m, 3m, 5m and 15m. One 1-minute candle-history request per symbol is resampled locally into higher timeframes.
- Display refresh: 5 seconds using `streamlit-autorefresh`.
- Execution: manual only; no order placement functions are included.
- A full universe scan is user-triggered. Five-second UI refresh does not mean a full 500-stock REST rescan every five seconds. That would generate excessive API traffic and likely exceed practical rate limits. For true live prices at scale, add Dhan market-feed WebSocket subscription management and use it for quote updates while scheduling candle/indicator recomputation separately.
- The NIFTY 500 constituents list is separate from Dhan's scrip master; upload both current CSVs. The app does not assume the instrument master itself identifies index membership.
- Overall BUY/SELL requires at least three selected timeframe votes aligned (or all selected timeframes if fewer than three are selected); otherwise WAIT.


## V3 addition: 30-minute root-chart analysis
- Added 30m to the multi-timeframe scan and default timeframe selection.
- Added a dedicated selected-stock 30m chart panel with Close, EMA20 and EMA50.
- Added a 30m trend-context label: BULLISH, BEARISH or NEUTRAL.
- 30m candles are resampled locally from the Dhan 1-minute history response; no unsupported 30m Dhan interval is requested.
- Use at least 10 calendar days of history (15 days if available) so the 30m series has enough bars for the EMA50 context.
- The 30m trend context is shown separately and does not silently override the existing multi-timeframe signal vote.
