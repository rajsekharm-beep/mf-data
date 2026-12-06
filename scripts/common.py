"""Shared helpers for the mf-data pipeline (NAV store for the MF Terminal app)."""
import datetime as dt
import json
import os
import re
import time

import requests

UA = {"User-Agent": "Mozilla/5.0 (compatible; mf-data-pipeline/1.0; personal research)"}
AMFI_NAV = "https://www.amfiindia.com/spages/NAVAll.txt"
MFAPI = "https://api.mfapi.in/mf"
# Same rule as the app: skip IDCW / payout / reinvestment / bonus plans (their NAV drops at each payout)
BAD = re.compile(r"idcw|payout|reinvest|dividend(?!\s*yield)|\bbonus\b", re.I)


def in_scope(name):
    return not BAD.search(name)


def http_get(url, tries=4, timeout=60, **kw):
    last = None
    for i in range(tries):
        try:
            r = requests.get(url, headers=UA, timeout=timeout, **kw)
            if r.status_code == 429:
                last = Exception("HTTP 429 (rate limited)")
                time.sleep(20 * (i + 1))
                continue
            r.raise_for_status()
            return r
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 ** i)
    raise last


def parse_navall(text):
    """Parse AMFI's NAVAll.txt into a list of dicts.

    Layout: a header line, then blocks of
        <category line, e.g. 'Open Ended Schemes(Equity Scheme - Large Cap Fund)'>
        <fund house name>
        <rows: code;ISIN payout/growth;ISIN reinvestment;name;NAV;date>
    """
    rows, cat, house = [], "", ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("Scheme Code"):
            continue
        p = line.split(";")
        if len(p) >= 6 and p[0].strip().isdigit():
            isin = (p[1] or "").strip()
            if isin in ("", "-"):
                isin = (p[2] or "").strip()
            try:
                nav = float(p[4])
            except ValueError:
                nav = None
            try:
                day = dt.datetime.strptime(p[5].strip(), "%d-%b-%Y").date()
            except ValueError:
                day = None
            rows.append({"code": int(p[0]), "isin": "" if isin == "-" else isin, "name": p[3].strip(),
                         "nav": nav, "date": day, "category": cat, "house": house})
        elif re.match(r"^(Open|Close|Interval)[^(]*\(", line):
            cat = re.sub(r"^[^(]*\(|\)\s*$", "", line)
        else:
            house = line
    return rows


def compact(points):
    """[(date, nav)] -> {'f': first ISO date, 't': [day offsets], 'v': [NAVs]} (sorted, unique days, NAV > 0)."""
    d = {}
    for day, nav in points:
        if nav is None or not nav > 0:
            continue
        d[day] = round(float(nav), 4)
    if not d:
        return None
    days = sorted(d)
    f = days[0]
    return {"f": f.isoformat(), "t": [(x - f).days for x in days], "v": [d[x] for x in days]}


def expand(obj):
    f = dt.date.fromisoformat(obj["f"])
    return [(f + dt.timedelta(days=o), v) for o, v in zip(obj["t"], obj["v"])]


def last_date(obj):
    return dt.date.fromisoformat(obj["f"]) + dt.timedelta(days=obj["t"][-1])


def find_jumps(points, thr=0.35):
    out = []
    for (d0, v0), (d1, v1) in zip(points, points[1:]):
        if v0 > 0 and abs(v1 / v0 - 1) > thr:
            out.append([d1.isoformat(), round(v1 / v0 - 1, 3)])
    return out


def save_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, separators=(",", ":"), ensure_ascii=False)


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def write_index(root, rows, spans, nav_to):
    """index.json rows: [code, name, isin, category, house, first date, last date]"""
    out = []
    for r in sorted(rows, key=lambda r: r["code"]):
        s = spans.get(str(r["code"]))
        if not s:
            continue
        last = max(s[1], r["date"].isoformat()) if r["date"] else s[1]
        out.append([r["code"], r["name"], r["isin"], r["category"], r["house"], s[0], last])
    save_json(os.path.join(root, "index.json"),
              {"meta": {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                        "nav_to": nav_to, "count": len(out)}, "rows": out})
    return len(out)


def github_output(key, value):
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"{key}={value}\n")
