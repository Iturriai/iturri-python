"""iturri — client for the Iturri verified market-data API.

Every bar carries a quality flag; filter on it. Zero hard dependencies;
if pandas is installed, bars() and features() return DataFrames.

    import iturri
    df = iturri.bars("BTC", "1h", start="2024-01-01", end="2024-02-01")
    df = df[df.quality == "verified"]

Iturri sells data and tooling only — nothing it returns is a trading
signal, a prediction, or financial advice.
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request

__version__ = "0.2.3"
BASE_URL = "https://iturri.ai"

# membership token: set iturri.token = "..." or export ITURRI_TOKEN.
# without it, priced endpoints raise with payment instructions (402).
import os as _os
token: str | None = _os.environ.get("ITURRI_TOKEN")

QUALITY = {0: "verified", 1: "raw", 2: "reconciled", 3: "interpolated",
           4: "disputed", 5: "outage"}


def _get(path: str, params: dict | None = None) -> dict:
    url = BASE_URL + path
    if params:
        url += "?" + urllib.parse.urlencode({k: v for k, v in params.items()
                                             if v is not None})
    headers = {"User-Agent": f"iturri-py/{__version__}"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code == 402:
            raise PermissionError(
                "402 payment required — set iturri.token (or ITURRI_TOKEN) to a "
                "membership token from https://iturri.ai/subscribe, or pay "
                "per-call with an x402 client") from None
        raise


def _maybe_frame(data: dict, quality_key: str | None = None):
    """Columnar dict → DataFrame when pandas is available, else plain dict."""
    try:
        import pandas as pd
    except ImportError:
        return data
    d = dict(data)
    t = pd.to_datetime(d.pop("t"), unit="s", utc=True).tz_convert(None)
    if quality_key and quality_key in d:
        d["quality"] = [QUALITY.get(q, "raw") for q in d.pop(quality_key)]
    df = pd.DataFrame(d, index=t)
    df.index.name = "timestamp"
    return df


def catalog() -> dict:
    """Full catalog: symbols, timeframes, ranges, pricing, quality legend. Free."""
    return _get("/api/catalog")


def bars(symbol: str, tf: str, start: str | None = None, end: str | None = None):
    """Quality-flagged OHLCV. Returns a DataFrame (pandas) or columnar dict.

    tf: crypto "1h"/"1d" · equities "1d_raw" (as-traded) / "1d_split".
    """
    r = _get("/api/bars", {"symbol": symbol, "tf": tf, "start": start, "end": end})
    out = _maybe_frame(r["data"], quality_key="q")
    if not isinstance(out, dict):
        out = out.rename(columns={"o": "open", "h": "high", "l": "low",
                                  "c": "close", "v": "volume"})
        out.attrs.update({k: r[k] for k in ("symbol", "tf", "datacard", "price_usd")
                          if k in r})
    return out


def features(symbol: str, tf: str, start: str | None = None, end: str | None = None):
    """Documented leakage-safe feature matrix rows (19 features + regime)."""
    r = _get("/api/features", {"symbol": symbol, "tf": tf, "start": start, "end": end})
    return _maybe_frame(r["data"])


def funding(symbol: str, start: str | None = None, end: str | None = None):
    """Perp funding-rate settlement history from listing date."""
    return _maybe_frame(_get("/api/funding", {"symbol": symbol, "start": start,
                                              "end": end})["data"])


def open_interest(symbol: str, start: str | None = None, end: str | None = None,
                  tf: str = "1h"):
    """Open interest with per-row quality flags. tf="1h" (default, full
    history) or "5m" (archive-native 5-min rows; use ranged pulls)."""
    return _maybe_frame(_get("/api/oi", {"symbol": symbol, "tf": tf,
                                         "start": start, "end": end})["data"],
                        quality_key="q")


def long_short(symbol: str, start: str | None = None, end: str | None = None):
    """Positioning ratios at 5-min cadence: top-trader long/short (accounts +
    positions), all-accounts long/short, taker buy/sell volume ratio."""
    return _maybe_frame(_get("/api/long_short", {"symbol": symbol,
                                                 "start": start, "end": end})["data"])


def orderflow(symbol: str, tf: str = "1h", start: str | None = None,
              end: str | None = None):
    """Taker buy/sell imbalance, trade counts, quote volume (1h/1d)."""
    return _maybe_frame(_get("/api/orderflow", {"symbol": symbol, "tf": tf,
                                                "start": start, "end": end})["data"])


def context(series: str, start: str | None = None, end: str | None = None):
    """Context series: fear_greed_1d, VIX_1d, DXY_1d, TNX_1d, DJI_1d."""
    return _maybe_frame(_get("/api/context", {"series": series, "start": start,
                                              "end": end})["data"])


def events(type: str | None = None, start: str | None = None,
           end: str | None = None) -> list[dict]:
    """Curated macro/crypto events (FOMC w/ surprise, halvings, incidents)."""
    return _get("/api/events", {"type": type, "start": start, "end": end})["events"]


def regime(symbol: str, timestamp: str) -> dict:
    """Descriptive market-state label for the bar at or before timestamp."""
    return _get("/api/regime", {"symbol": symbol, "timestamp": timestamp})


def validate(symbol: str, tf: str, start: str | None = None,
             end: str | None = None) -> dict:
    """Data-quality report for a spec before you backtest on it."""
    return _get("/api/validate", {"symbol": symbol, "tf": tf,
                                  "start": start, "end": end})


def bundle(pack: str) -> dict:
    """Signed download URLs for a training pack: 'crypto' or 'equities'."""
    h = {"Content-Type": "application/json",
         "User-Agent": f"iturri-py/{__version__}"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(
        BASE_URL + "/api/bundle", data=json.dumps({"pack": pack}).encode(),
        headers=h)
    with urllib.request.urlopen(req, timeout=60) as r:
        out = json.loads(r.read())
    out["signed_urls"] = [BASE_URL + u for u in out.get("signed_urls", [])]
    return out
