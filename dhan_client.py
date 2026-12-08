import requests
import pandas as pd
from datetime import datetime

BASE = "https://api.dhan.co/v2"

class DhanAPIError(RuntimeError):
    pass

class DhanClient:
    def __init__(self, client_id: str, access_token: str):
        self.session = requests.Session()
        self.session.headers.update({
            "access-token": access_token,
            "client-id": client_id,
            "Content-Type": "application/json",
            "Accept": "application/json",
        })

    def intraday(self, instrument: dict, interval: int, start: datetime, end: datetime) -> pd.DataFrame:
        # Dhan API supports 1, 5, 15, 25 and 60-minute candles.
        if interval not in (1, 5, 15, 25, 60):
            raise ValueError("Dhan intraday interval must be 1, 5, 15, 25 or 60.")
        payload = {
            "securityId": str(instrument["security_id"]),
            "exchangeSegment": instrument["exchange_segment"],
            "instrument": instrument.get("instrument", "EQUITY"),
            "interval": str(interval),
            "oi": False,
            "fromDate": start.strftime("%Y-%m-%d %H:%M:%S"),
            "toDate": end.strftime("%Y-%m-%d %H:%M:%S"),
        }
        resp = self.session.post(f"{BASE}/charts/intraday", json=payload, timeout=25)
        if resp.status_code != 200:
            raise DhanAPIError(f"Dhan HTTP {resp.status_code}: {resp.text[:350]}")
        data = resp.json()
        if not isinstance(data, dict) or not data.get("timestamp"):
            raise DhanAPIError(f"No candle data returned for {instrument['symbol']}: {str(data)[:250]}")
        df = pd.DataFrame({
            "open": data.get("open", []), "high": data.get("high", []),
            "low": data.get("low", []), "close": data.get("close", []),
            "volume": data.get("volume", []), "timestamp": data.get("timestamp", []),
        })
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="s", utc=True).dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
        df = df.set_index("timestamp").sort_index()
        df = df[["open","high","low","close","volume"]].apply(pd.to_numeric, errors="coerce").dropna()
        # Exclude a candle whose interval has not closed yet (all signals are close-confirmed).
        now_ist = pd.Timestamp.now(tz="Asia/Kolkata").tz_localize(None)
        current_bucket = now_ist.floor(f"{interval}min")
        df = df[df.index < current_bucket]
        return df
