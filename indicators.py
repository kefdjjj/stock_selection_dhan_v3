import numpy as np
import pandas as pd

def _true_range(df):
    prev = df["close"].shift(1)
    return pd.concat([(df.high-df.low), (df.high-prev).abs(), (df.low-prev).abs()], axis=1).max(axis=1)

def _heikin_ashi(df):
    ha_close = (df.open + df.high + df.low + df.close) / 4
    ha_open = pd.Series(index=df.index, dtype=float)
    if len(df):
        ha_open.iloc[0] = (df.open.iloc[0] + df.close.iloc[0]) / 2
        for i in range(1, len(df)):
            ha_open.iloc[i] = (ha_open.iloc[i-1] + ha_close.iloc[i-1]) / 2
    return ha_open, ha_close

def engulfing_ema(df, strict=False, trend_filter=False):
    d = df.copy()
    prev_bear = d.close.shift(1) < d.open.shift(1)
    prev_bull = d.close.shift(1) > d.open.shift(1)
    curr_bull = d.close > d.open
    curr_bear = d.close < d.open
    strict_bull = curr_bull & prev_bear & (d.open <= d.close.shift(1)) & (d.close >= d.open.shift(1))
    strict_bear = curr_bear & prev_bull & (d.open >= d.close.shift(1)) & (d.close <= d.open.shift(1))
    relaxed_bull = curr_bull & prev_bear & (d.close > d.open.shift(1))
    relaxed_bear = curr_bear & prev_bull & (d.close < d.open.shift(1))
    bull = strict_bull if strict else relaxed_bull
    bear = strict_bear if strict else relaxed_bear
    d["ema3"] = d.close.ewm(span=3, adjust=False).mean()
    d["ema30"] = d.close.ewm(span=30, adjust=False).mean()
    if trend_filter:
        bull &= d.ema3 > d.ema30
        bear &= d.ema3 < d.ema30
    d["engulf_buy"] = bull.fillna(False)
    d["engulf_sell"] = bear.fillna(False)
    return d

def orderflow_absorption(df, vol_mult=1.5, delta_threshold=15, wick_ratio=1.2,
                         stack_required=3, sweep_lookback=10, require_sweep=False):
    d = df.copy()
    rng = (d.high-d.low).clip(lower=1e-9)
    body = (d.close-d.open).abs().clip(lower=1e-9)
    # Important: this reproduces the submitted Pine script's close-location volume proxy,
    # not exchange bid/ask aggressor volume or a true footprint feed.
    buy_share = ((d.close-d.low)/rng).clip(0,1)
    buy_vol = d.volume * buy_share
    sell_vol = d.volume - buy_vol
    delta = buy_vol-sell_vol
    delta_pct = (delta/d.volume.replace(0,np.nan)*100).fillna(0)
    avg_vol = d.volume.rolling(20).mean()
    high_vol = d.volume > avg_vol*vol_mult
    upper_wick = d.high - d[["open","close"]].max(axis=1)
    lower_wick = d[["open","close"]].min(axis=1) - d.low
    bull_abs = high_vol & (delta_pct <= -delta_threshold) & (lower_wick >= body*wick_ratio) & (d.close>d.open)
    bear_abs = high_vol & (delta_pct >= delta_threshold) & (upper_wick >= body*wick_ratio) & (d.close<d.open)
    prev_hi = d.high.shift(1).rolling(sweep_lookback).max()
    prev_lo = d.low.shift(1).rolling(sweep_lookback).min()
    bull_sweep = (d.low<prev_lo) & (d.close>prev_lo)
    bear_sweep = (d.high>prev_hi) & (d.close<prev_hi)
    # Pine's synthetic diagonal ladder is a price-location approximation, not bid/ask-at-price data.
    levels = 10
    row_vol = d.volume/levels
    mid = (d.high+d.low)/2
    buy_stack, sell_stack = [], []
    for i in range(1, levels):
        lower_p = d.low + (d.high-d.low)*(i-.5)/levels
        upper_p = d.low + (d.high-d.low)*(i+.5)/levels
        lower_share = (.5+(lower_p-mid)/rng).clip(.05,.95)
        upper_share = (.5+(upper_p-mid)/rng).clip(.05,.95)
        lower_sell = row_vol*(1-lower_share)
        upper_buy = row_vol*upper_share
        buy_stack.append(upper_buy > lower_sell*3.0)
        sell_stack.append(lower_sell > upper_buy*3.0)
    # Max consecutive diagonal comparisons within each candle
    def max_run(arrays):
        out = pd.Series(0, index=d.index)
        run = pd.Series(0, index=d.index)
        for a in arrays:
            run = (run+1).where(a,0)
            out = pd.concat([out,run],axis=1).max(axis=1)
        return out
    bs = max_run(buy_stack); ss = max_run(sell_stack)
    raw_buy = bull_abs & ((bs>=stack_required)|bull_sweep) & ((not require_sweep)|bull_sweep)
    raw_sell = bear_abs & ((ss>=stack_required)|bear_sweep) & ((not require_sweep)|bear_sweep)
    d["delta"] = delta
    d["delta_pct"] = delta_pct
    d["buy_absorption"] = bull_abs
    d["sell_absorption"] = bear_abs
    d["bull_sweep"] = bull_sweep
    d["bear_sweep"] = bear_sweep
    d["buy_stack"] = bs
    d["sell_stack"] = ss
    d["flow_buy"] = raw_buy.fillna(False)
    d["flow_sell"] = raw_sell.fillna(False)
    return d

def tsq_ha(df, use_ema_filter=True):
    d = df.copy()
    tr = _true_range(d)
    vol = d.volume.replace(0,np.nan).fillna(1)
    impact = np.log(tr/vol + 1)
    mean = impact.rolling(20).mean()
    std = impact.rolling(20).std(ddof=1)
    z = ((impact-mean)/std.replace(0,np.nan)).fillna(0)
    ema50 = d.close.ewm(span=50, adjust=False).mean()
    down = d.close < ema50
    up = d.close > ema50
    seller_exh = (z>2.0)&down&(d.close<d.open)
    buyer_exh = (z>2.0)&up&(d.close>d.open)
    ha_o, ha_c = _heikin_ashi(d)
    prev_bear = ha_c.shift(1)<ha_o.shift(1)
    prev_bull = ha_c.shift(1)>ha_o.shift(1)
    ha_bull = prev_bear&(ha_c>ha_o)&(ha_c>ha_o.shift(1))
    ha_bear = prev_bull&(ha_c<ha_o)&(ha_c<ha_o.shift(1))
    ema200 = d.close.ewm(span=200, adjust=False).mean()
    if use_ema_filter:
        ha_bull &= d.close>ema200
        ha_bear &= d.close<ema200
    d["tsq_z"] = z
    d["seller_exhaustion"] = seller_exh.fillna(False)
    d["buyer_exhaustion"] = buyer_exh.fillna(False)
    d["ha_bull"] = ha_bull.fillna(False)
    d["ha_bear"] = ha_bear.fillna(False)
    d["ema200"] = ema200
    return d
