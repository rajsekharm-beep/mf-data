"""Fetches delayed quotes for the top tiles (NSE index levels, Yahoo for Sensex, gold, silver, USD/INR, S&P 500, Nasdaq)
and writes quotes.json. If a source fails, the previous value is kept and marked as old, so the file is never emptied."""
import argparse
import datetime as dt
import json
import os
import sys

import requests

from common import UA, load_json, save_json

# label shown on the tile -> NSE index name
NSE = {"Nifty 50": "NIFTY 50", "Nifty Next 50": "NIFTY NEXT 50", "Nifty 500": "NIFTY 500",
       "Nifty Midcap 150": "NIFTY MIDCAP 150", "Nifty Smallcap 250": "NIFTY SMALLCAP 250", "Nifty Bank": "NIFTY BANK"}
# label -> Yahoo symbol
YAHOO = {"Sensex": "^BSESN", "Gold": "GC=F", "Silver": "SI=F", "USD/INR": "INR=X", "S&P 500": "^GSPC", "Nasdaq": "^IXIC"}
# fallback Yahoo symbols for NSE indices if the NSE site refuses us
YAHOO_NSE = {"Nifty 50": "^NSEI", "Nifty Bank": "^NSEBANK"}
OZ_GRAMS = 31.1035


def now_iso():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def yahoo(symbol, session=None):
    """One Yahoo symbol: price, previous close, time and the last ~22 daily closes for the little trend line."""
    s = session or requests
    r = s.get("https://query1.finance.yahoo.com/v8/finance/chart/" + requests.utils.quote(symbol, safe="") + "?range=1mo&interval=1d",
              headers=UA, timeout=30)
    r.raise_for_status()
    res = r.json()["chart"]["result"][0]
    closes = [c for c in res["indicators"]["quote"][0]["close"] if c is not None]
    price = res["meta"].get("regularMarketPrice") or closes[-1]
    # the last daily bar is today's (live) bar, so yesterday is the one before it
    prev = closes[-2] if len(closes) > 1 and abs(closes[-1] - price) <= 1e-6 * max(1, abs(price)) else closes[-1]
    t = res["meta"].get("regularMarketTime")
    when = dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat(timespec="seconds") if t else now_iso()
    return {"p": round(price, 4), "prev": round(prev, 4), "t": when, "sp": [round(c, 4) for c in closes[-22:]]}


def nse_all():
    s = requests.Session()
    h = {**UA, "Accept": "application/json", "Referer": "https://www.nseindia.com/"}
    try:
        s.get("https://www.nseindia.com", headers=UA, timeout=20)   # picks up the cookies NSE likes
    except Exception:  # noqa: BLE001
        pass
    r = s.get("https://www.nseindia.com/api/allIndices", headers=h, timeout=30)
    r.raise_for_status()
    j = r.json()
    out = {}
    for row in j.get("data", []):
        name = row.get("index") or row.get("indexSymbol")
        last = row.get("last") if row.get("last") is not None else row.get("lastPrice")
        prev = row.get("previousClose")
        if name and last is not None and prev:
            out[str(name).upper()] = (float(last), float(prev))
    return out, j.get("timestamp")


def build(prev_path, out_path, fetch_yahoo=yahoo, fetch_nse=nse_all):
    old = (load_json(prev_path, {}) or {}).get("items", {})
    items, errors = {}, []
    try:
        nse, ts = fetch_nse()
    except Exception as e:  # noqa: BLE001
        nse, ts = {}, None
        errors.append("NSE: " + str(e)[:80])
    for label, key in NSE.items():
        if key in nse:
            p, prev = nse[key]
            items[label] = {"p": round(p, 2), "prev": round(prev, 2), "t": now_iso(), "src": "NSE"}
    wanted = dict(YAHOO)
    for label, sym in YAHOO_NSE.items():
        if label not in items:
            wanted[label] = sym
    for label, sym in wanted.items():
        try:
            q = fetch_yahoo(sym)
            q["src"] = "Yahoo"
            if label in items:       # keep the NSE level, borrow Yahoo's history for the trend line
                items[label]["sp"] = q["sp"]
            else:
                items[label] = q
        except Exception as e:  # noqa: BLE001
            errors.append(f"{label}: {str(e)[:60]}")
    # trend lines for NSE items that Yahoo could not give
    for label, q in items.items():
        q["c"] = round(q["p"] - q["prev"], 4)
        q["pc"] = round((q["p"] / q["prev"] - 1) * 100, 3) if q["prev"] else 0
    # gold and silver are US-dollar futures: add an indicative rupee value (before import duty and GST)
    fx = items.get("USD/INR", {}).get("p")
    if fx and "Gold" in items:
        items["Gold"]["inr"], items["Gold"]["inr_unit"] = round(items["Gold"]["p"] * fx / OZ_GRAMS * 10), "per 10 g"
    if fx and "Silver" in items:
        items["Silver"]["inr"], items["Silver"]["inr_unit"] = round(items["Silver"]["p"] * fx / OZ_GRAMS * 1000), "per kg"
    # anything that failed keeps its last value, marked old
    for label, q in old.items():
        if label not in items and q.get("p"):
            q["old"] = True
            items[label] = q
    if not items:
        sys.exit("No quotes at all; leaving the previous file untouched. Errors: " + "; ".join(errors))
    save_json(out_path, {"meta": {"updated": now_iso(), "errors": errors, "nse_time": ts}, "items": items})
    return items, errors


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--prev", default="prev_quotes.json")
    ap.add_argument("--out", default="quotes.json")
    a = ap.parse_args()
    its, errs = build(a.prev, a.out)
    print(f"{len(its)} quotes written; problems: {errs or 'none'}")
