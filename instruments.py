import pandas as pd
from pathlib import Path

MASTER_URL = "https://images.dhan.co/api-data/api-scrip-master.csv"

def load_instruments(uploaded=None):
    if uploaded is not None:
        raw = pd.read_csv(uploaded, low_memory=False)
    else:
        path = Path("data/api-scrip-master.csv")
        if path.exists():
            raw = pd.read_csv(path, low_memory=False)
        else:
            # Avoid silently using stale IDs; users can upload the current Dhan scrip master.
            return pd.DataFrame()
    raw.columns = [str(c).strip().upper().replace(" ", "_") for c in raw.columns]
    return raw

def resolve_watchlist(symbols, raw):
    if raw.empty:
        return [], symbols
    # Dhan scrip master schema can evolve; resolve common column aliases.
    colmap = {c: c for c in raw.columns}
    sym_col = next((colmap[c] for c in ("SEM_TRADING_SYMBOL","TRADING_SYMBOL","SYMBOL","SEM_CUSTOM_SYMBOL") if c in colmap), None)
    sid_col = next((colmap[c] for c in ("SEM_SMST_SECURITY_ID","SECURITY_ID","SEM_SECURITY_ID") if c in colmap), None)
    seg_col = next((colmap[c] for c in ("SEM_EXM_EXCH_ID","EXCHANGE_SEGMENT","EXCHANGE") if c in colmap), None)
    inst_col = next((colmap[c] for c in ("SEM_INSTRUMENT_NAME","INSTRUMENT","INSTRUMENT_TYPE") if c in colmap), None)
    if not all((sym_col,sid_col,seg_col)):
        raise ValueError("Scrip master columns not recognized. Please upload Dhan's latest API scrip-master CSV.")
    raw = raw.copy()
    raw["_SYM"] = raw[sym_col].astype(str).str.upper().str.strip()
    raw["_SEG"] = raw[seg_col].astype(str).str.upper().str.strip()
    # NSE cash equities only; skip futures/options and BSE duplicates.
    raw = raw[raw["_SEG"].isin(["NSE","NSE_EQ","NSE EQUITY"])]
    if inst_col:
        raw = raw[raw[inst_col].astype(str).str.upper().str.contains("EQUITY|EQ", regex=True, na=False)]
    result, missing = [], []
    for sym in symbols:
        rows = raw[raw["_SYM"] == sym.upper()]
        if rows.empty:
            missing.append(sym)
            continue
        r = rows.iloc[0]
        result.append({
            "symbol": sym.upper(), "security_id": str(r[sid_col]),
            "exchange_segment": "NSE_EQ", "instrument": "EQUITY"
        })
    return result, missing
