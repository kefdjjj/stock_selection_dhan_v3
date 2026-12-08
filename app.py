import sys
from pathlib import Path

# Ensure the repository root is importable on Streamlit Cloud.
ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import streamlit as st
import pandas as pd
from datetime import datetime, timedelta
from streamlit_autorefresh import st_autorefresh
from core.dhan_client import DhanClient
from core.scanner import build_detail
from core.instruments import load_instruments, resolve_watchlist

st.set_page_config(page_title="Dhan Stock Selection Terminal V3", page_icon="📈", layout="wide")
st_autorefresh(interval=5000, key="v2_display_refresh")
st.markdown("""
<style>
.stApp{background:#0b1220;color:#e7edf7}
[data-testid="stMetric"]{background:#121d30;padding:14px;border:1px solid #26364f;border-radius:12px}
section[data-testid="stSidebar"]{background:#101a2b}
</style>""", unsafe_allow_html=True)
st.title("📈 DHAN STOCK SELECTION TERMINAL V3")
st.caption("NIFTY 500 • Intraday • 1m / 3m / 5m / 15m / 30m confluence • Manual execution only")

with st.sidebar:
    st.header("Dhan connection")
    client_id = st.text_input("Dhan Client ID", value=st.secrets.get("DHAN_CLIENT_ID",""), type="password")
    access_token = st.text_input("Dhan Access Token", value=st.secrets.get("DHAN_ACCESS_TOKEN",""), type="password")
    st.caption("Store credentials in Streamlit Secrets. Never commit tokens to GitHub.")
    st.divider()
    st.header("NIFTY 500 universe")
    master_file = st.file_uploader("Latest Dhan scrip-master CSV", type=["csv"])
    constituents_file = st.file_uploader("NIFTY 500 constituents CSV", type=["csv"])
    st.caption("Constituent file must contain a Symbol, Ticker or Tradingsymbol column.")
    st.divider()
    st.header("Timeframes")
    timeframes = st.multiselect("Scan timeframes", ["1m","3m","5m","15m","30m"], default=["1m","3m","5m","15m","30m"])
    lookback_days = st.selectbox("Intraday history (calendar days)", [5,10,15], index=1)
    st.divider()
    st.header("Signal settings")
    strict_engulf = st.checkbox("Strict engulfing", value=False)
    ema_filter = st.checkbox("EMA 3/30 trend confirmation", value=False)
    ha_filter = st.checkbox("HA 200 EMA filter", value=True)
    sweep_filter = st.checkbox("Require liquidity sweep for absorption", value=False)
    st.divider()
    st.metric("Display refresh", "5 seconds")
    st.caption("The 5-second refresh updates the dashboard display only. It does not repeatedly request 500-stock history from Dhan.")

if not client_id or not access_token:
    st.info("Enter Dhan credentials in the sidebar or configure DHAN_CLIENT_ID and DHAN_ACCESS_TOKEN in Streamlit Secrets.")
    st.stop()
if not master_file or not constituents_file:
    st.info("Upload both the latest Dhan scrip-master CSV and current NIFTY 500 constituents CSV to load the stock universe.")
    st.stop()
if not timeframes:
    st.warning("Select at least one timeframe.")
    st.stop()

try:
    master = load_instruments(master_file)
    constituents = pd.read_csv(constituents_file)
    sym_col = next((c for c in constituents.columns if str(c).strip().lower() in ("symbol","ticker","tradingsymbol")), None)
    if sym_col is None:
        raise ValueError("NIFTY 500 constituents file needs a Symbol, Ticker or Tradingsymbol column.")
    symbols = constituents[sym_col].dropna().astype(str).str.upper().str.strip().drop_duplicates().tolist()
    resolved, missing = resolve_watchlist(symbols, master)
    dhan = DhanClient(client_id, access_token)
except Exception as e:
    st.error(f"Universe/connection setup error: {e}")
    st.stop()

m1,m2,m3,m4 = st.columns(4)
m1.metric("Constituents", len(symbols))
m2.metric("Mapped to Dhan", len(resolved))
m3.metric("Timeframes", " / ".join(timeframes))
m4.metric("Execution", "Manual only")
if missing:
    with st.expander(f"Unmapped symbols ({len(missing)})"):
        st.write(", ".join(missing))

st.warning("A full NIFTY 500 refresh requires up to 500 Dhan historical-candle requests. The 5-second setting is a UI refresh target, not a promise that all 500 stocks are rescanned every 5 seconds. The 30m chart is built locally from the 1m response; it is not a separate Dhan API interval request. Run scans deliberately and observe Dhan API rate limits.")
scan = st.button("🔄 Run full NIFTY 500 scan", type="primary", use_container_width=True)
if "v2_scan_result" not in st.session_state:
    st.session_state.v2_scan_result = None

if scan:
    progress = st.progress(0)
    status = st.empty()
    rows, errors, chart_store = [], [], {}
    from_dt, to_dt = datetime.now()-timedelta(days=lookback_days), datetime.now()
    # One 1-minute history request per symbol; higher timeframes are aggregated locally.
    for i, instrument in enumerate(resolved):
        status.write(f"Scanning {instrument['symbol']} — {i+1}/{len(resolved)}")
        try:
            base = dhan.intraday(instrument, 1, from_dt, to_dt)
            tf_results = {}
            chart_30m = base.resample("30min", label="left", closed="left").agg(
                {"open":"first","high":"max","low":"min","close":"last","volume":"sum"}).dropna()
            if len(chart_30m):
                chart_30m = chart_30m.copy()
                chart_30m["EMA20"] = chart_30m["close"].ewm(span=20, adjust=False).mean()
                chart_30m["EMA50"] = chart_30m["close"].ewm(span=50, adjust=False).mean()
                chart_store[instrument["symbol"]] = chart_30m.tail(100)
            for tf in timeframes:
                mins = int(tf[:-1])
                candles = base if mins == 1 else base.resample(f"{mins}min", label="left", closed="left").agg(
                    {"open":"first","high":"max","low":"min","close":"last","volume":"sum"}).dropna()
                # Require enough bars for the strategy indicators; 30m bars need a longer history window.
                minimum_bars = 60 if mins < 30 else 50
                if len(candles) < minimum_bars:
                    continue
                tf_results[tf] = build_detail(instrument, candles, strict_engulf, ema_filter, ha_filter, sweep_filter)
            if not tf_results:
                errors.append(f"{instrument['symbol']}: insufficient completed candles")
                continue
            buy_votes = sum(v["final_signal"] == "BUY" for v in tf_results.values())
            sell_votes = sum(v["final_signal"] == "SELL" for v in tf_results.values())
            # Intraday high-conviction shortlist: at least 3 aligned selected timeframes.
            overall = "BUY" if buy_votes >= min(3,len(timeframes)) and buy_votes > sell_votes else (
                "SELL" if sell_votes >= min(3,len(timeframes)) and sell_votes > buy_votes else "WAIT")
            preferred = tf_results.get("5m") or tf_results.get("3m") or tf_results.get("15m") or next(iter(tf_results.values()))
            row = dict(preferred)
            row["final_signal"] = overall
            row["timeframe_votes"] = f"{buy_votes} BUY / {sell_votes} SELL"
            row["30m_trend"] = "N/A"
            if "30m" in chart_store and len(chart_store[instrument["symbol"]]) >= 50:
                c30 = chart_store[instrument["symbol"]]
                last30 = c30.iloc[-1]
                row["30m_trend"] = "BULLISH" if last30.close > last30.EMA20 > last30.EMA50 else (
                    "BEARISH" if last30.close < last30.EMA20 < last30.EMA50 else "NEUTRAL")
            for tf in timeframes:
                row[f"{tf}_signal"] = tf_results.get(tf,{}).get("final_signal","N/A")
            rows.append(row)
        except Exception as e:
            errors.append(f"{instrument['symbol']}: {e}")
        progress.progress((i+1)/max(1,len(resolved)))
    st.session_state.v2_scan_result = (pd.DataFrame(rows), errors, list(timeframes), datetime.now(), chart_store)
    status.empty()
    progress.empty()

result = st.session_state.v2_scan_result
if result:
    df, errors, used_tfs, scanned_at, chart_store = result
    st.caption(f"Last completed full scan: {scanned_at:%d %b %Y %H:%M:%S}")
    if errors:
        with st.expander(f"Data issues ({len(errors)})"):
            for err in errors: st.write("• "+err)
    if not df.empty:
        df = df.sort_values(["confluence_score","volume_ratio"], ascending=False)
        buy_count = int((df.final_signal=="BUY").sum())
        sell_count = int((df.final_signal=="SELL").sum())
        wait_count = int((df.final_signal=="WAIT").sum())
        a,b,c = st.columns(3)
        a.metric("BUY candidates",buy_count)
        b.metric("SELL candidates",sell_count)
        c.metric("WAIT",wait_count)
        st.subheader("NIFTY 500 intraday shortlist")
        tfcols = [f"{tf}_signal" for tf in used_tfs]
        cols = ["symbol","ltp","change_pct","final_signal","timeframe_votes"]+tfcols+[
            "30m_trend","confluence_score","engulfing_signal","absorption_signal","ha_ema_signal",
            "tsq_exhaustion","volume_ratio","entry","stop_loss","target1","target2","target3"]
        cols = [c for c in cols if c in df.columns]
        st.dataframe(df[cols], use_container_width=True, hide_index=True)
        chosen = st.selectbox("Inspect stock",df.symbol.tolist())
        r = df[df.symbol==chosen].iloc[0]
        st.subheader(f"{chosen} — timeframe confirmation")
        st.json({"overall_signal":r.final_signal,"timeframe_signals":{tf:r.get(f"{tf}_signal","N/A") for tf in used_tfs},
                 "30m_trend_context":r.get("30m_trend","N/A"),
                 "entry":r.entry,"stop_loss":r.stop_loss,"T1":r.target1,"T2":r.target2,"T3":r.target3})
        st.subheader(f"{chosen} — 30-minute root chart analysis")
        chart30 = chart_store.get(chosen)
        if chart30 is not None and not chart30.empty:
            st.caption("30m candles are aggregated locally from Dhan 1-minute history. EMA20/EMA50 provide higher-timeframe trend context.")
            st.line_chart(chart30[["close","EMA20","EMA50"]], use_container_width=True)
            latest30 = chart30.iloc[-1]
            x1,x2,x3 = st.columns(3)
            x1.metric("30m Close", f"{latest30.close:.2f}")
            x2.metric("30m EMA20", f"{latest30.EMA20:.2f}")
            x3.metric("30m EMA50", f"{latest30.EMA50:.2f}")
            st.write(f"30m trend context: **{r.get('30m_trend','N/A')}**")
        else:
            st.info("30-minute chart data is not available for this stock. Increase the history lookback or check Dhan candle coverage.")
        st.download_button("Download scan results CSV",df.to_csv(index=False).encode("utf-8"),
                           file_name=f"dhan_nifty500_scan_{scanned_at:%Y%m%d_%H%M}.csv",mime="text/csv")
    else:
        st.warning("No usable scan rows returned. Check API access, scrip mapping and candle history.")
else:
    st.info("Run the full scan to create your NIFTY 500 intraday shortlist. The dashboard retains the latest results during 5-second display refreshes.")

st.divider()
st.caption("Signals are heuristic screening outputs, not probabilities or guaranteed predictions. No orders are placed. Validate liquidity, spreads, slippage, news and risk independently.")
