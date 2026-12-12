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


ISIN_RE = re.compile(r"^IN[A-Z0-9]{10}$")
NUM_RE = re.compile(r"^-?\d+(\.\d+)?$")
DATE_FORMATS = ("%d-%b-%Y", "%d-%b-%y", "%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d", "%d %b %Y", "%d-%B-%Y")


def parse_date(s):
    s = (s or "").strip()
    for cand in (s, s.split(" ")[0] if s else s):
        for f in DATE_FORMATS:
            try:
                return dt.datetime.strptime(cand, f).date()
            except ValueError:
                continue
    return None


def parse_row(parts):
    """One data row, whatever the column order: finds the date, the ISINs, the name and the NAV by what they look like."""
    f = [x.strip() for x in parts]
    code, rest = int(f[0]), f[1:]
    day = None
    for i in range(len(rest) - 1, -1, -1):
        day = parse_date(rest[i])
        if day:
            break
    isins = [x for x in rest if ISIN_RE.match(x)]
    names = [(len(x), i) for i, x in enumerate(rest)
             if x and x != "-" and not ISIN_RE.match(x) and not NUM_RE.match(x) and parse_date(x) is None]
    if not names:
        return None
    _, ni = max(names)
    nav = None
    for x in rest[ni + 1:]:
        if ISIN_RE.match(x) or x == "-":
            continue
        nav = float(x) if NUM_RE.match(x) else None
        break
    return {"code": code, "isin": isins[0] if isins else "", "name": rest[ni], "nav": nav, "date": day}


def parse_navall(text):
    """Parse AMFI's NAVAll.txt into a list of dicts.

    Layout: a header line, then blocks of
        <category line, e.g. 'Open Ended Schemes(Equity Scheme - Large Cap Fund)'>
        <fund house name>
        <data rows separated by ';' (the column order is detected from the row itself)>
    """
    rows, cat, house = [], "", ""
    for raw in text.splitlines():
        line = raw.strip().lstrip("\ufeff")
        if not line or line.lower().startswith("scheme code"):
            continue
        p = line.split(";")
        if len(p) >= 5 and p[0].strip().isdigit():
            r = parse_row(p)
            if r:
                r["category"], r["house"] = cat, house
                rows.append(r)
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
    folder = os.path.dirname(path)
    if folder:                      # a bare file name like 'quotes.json' has no folder to create
        os.makedirs(folder, exist_ok=True)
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
