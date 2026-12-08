import pandas as pd
from .indicators import engulfing_ema, orderflow_absorption, tsq_ha, _true_range

def _trade_levels(df, side):
    last = df.iloc[-1]
    atr = _true_range(df).rolling(14).mean().iloc[-1]
    entry = float(last.close)
    if pd.isna(atr) or atr <= 0:
        return (None,)*5
    if side == "BUY":
        sl = float(last.low - atr*.15)
        risk = entry-sl
        if risk <= 0 or risk > atr*2: return (None,)*5
        return entry,sl,entry+risk,entry+2*risk,entry+3*risk
    sl = float(last.high + atr*.15)
    risk = sl-entry
    if risk <= 0 or risk > atr*2: return (None,)*5
    return entry,sl,entry-risk,entry-2*risk,entry-3*risk

def build_detail(instrument, candles, strict=False, ema_filter=False, ha_filter=True, sweep_filter=False):
    d = engulfing_ema(candles, strict, ema_filter)
    d = orderflow_absorption(d, require_sweep=sweep_filter)
    d = tsq_ha(d, ha_filter)
    x = d.iloc[-1]
    eng = "BUY" if x.engulf_buy else "SELL" if x.engulf_sell else "NONE"
    flow = "BUY" if x.flow_buy else "SELL" if x.flow_sell else "NONE"
    ha = "BUY" if x.ha_bull else "SELL" if x.ha_bear else "NONE"
    tsq = "SELLER EXHAUSTION" if x.seller_exhaustion else "BUYER EXHAUSTION" if x.buyer_exhaustion else "NORMAL"
    votes_buy = int(eng=="BUY")+int(flow=="BUY")+int(ha=="BUY")
    votes_sell = int(eng=="SELL")+int(flow=="SELL")+int(ha=="SELL")
    side = "BUY" if votes_buy>=2 and votes_buy>votes_sell else "SELL" if votes_sell>=2 and votes_sell>votes_buy else "WAIT"
    levels = _trade_levels(d, side) if side!="WAIT" else (None,)*5
    prev_close = float(d.close.iloc[-2]) if len(d)>1 else float(x.close)
    return {
        "symbol":instrument["symbol"], "last_candle":str(d.index[-1]),
        "ltp":float(x.close), "change_pct":(float(x.close)/prev_close-1)*100 if prev_close else 0,
        "engulfing_signal":eng, "absorption_signal":flow,
        "ha_ema_signal":ha, "tsq_exhaustion":tsq,
        "delta_pct_estimated":float(x.delta_pct), "buy_stack":int(x.buy_stack),
        "sell_stack":int(x.sell_stack), "tsq_z":float(x.tsq_z),
        "confluence_score":max(votes_buy,votes_sell),
        "final_signal":side, "entry":levels[0], "stop_loss":levels[1],
        "target1":levels[2], "target2":levels[3], "target3":levels[4],
        "volume_ratio":float(x.volume/(d.volume.rolling(20).mean().iloc[-1] or 1))
    }

def scan_universe(instrument, candles, strict=False, ema_filter=False, ha_filter=True, sweep_filter=False):
    return build_detail(instrument,candles,strict,ema_filter,ha_filter,sweep_filter)
