"""Checks, from GitHub's servers, which data sources actually work. Prints a Markdown report."""
import re
import time

import requests

from common import AMFI_NAV, MFAPI, UA, in_scope, parse_navall

OUT = []


def line(s=""):
    OUT.append(s)
    print(s)


def probe(name, url, headers=None, expect=None):
    t = time.time()
    try:
        r = requests.get(url, headers={**UA, **(headers or {})}, timeout=40, allow_redirects=True)
        ms = int((time.time() - t) * 1000)
        ok = r.status_code == 200
        note = f"{len(r.content):,} bytes, {ms} ms"
        if expect and ok:
            try:
                note += " | " + expect(r)
            except Exception as e:  # noqa: BLE001
                note += f" | could not read the answer ({str(e)[:60]})"
        line(f"| {name} | {'OK' if ok else 'FAIL'} | {r.status_code} | {note} |")
        return r if ok else None
    except Exception as e:  # noqa: BLE001
        line(f"| {name} | FAIL | - | {str(e)[:100]} |")
        return None


HEAD = "| Source | Result | HTTP | Detail |\n|---|---|---|---|"
line("# Data source probe (run from GitHub's servers)\n")
line("## NAV sources\n")
line(HEAD)
r = probe("AMFI NAVAll.txt", AMFI_NAV)
if r:
    rows = parse_navall(r.text)
    sc = [x for x in rows if in_scope(x["name"])]
    dates = sorted({x["date"] for x in rows if x["date"]})
    raw = [l for l in r.text.splitlines() if l.strip()]
    line("\n```\nRAW SAMPLE (first 4 lines, then 3 data lines)\n" + "\n".join(l[:200] for l in raw[:4]) + "\n"
         + "\n".join(l[:200] for l in raw if l.split(";")[0].strip().isdigit())[:700].split("\n")[0] + "\n```\n")
    line("```\nPARSED SAMPLE: " + str(rows[:2]) + "\nrows with a date: %d, with a NAV: %d, names containing IDCW/dividend: %d\n```\n" % (
        sum(1 for x in rows if x["date"]), sum(1 for x in rows if x["nav"]), sum(1 for x in rows if not in_scope(x["name"]))))
    line(f"| NAVAll parse | OK | - | {len(rows)} rows, {len(sc)} in scope, latest NAV date {dates[-1] if dates else '?'}, "
         f"{len({x['house'] for x in rows})} fund houses, {len({x['category'] for x in rows})} categories |")
probe("MFapi scheme list", MFAPI, expect=lambda r: f"{len(r.json())} schemes")
t = time.time()
bad = 0
for code in (120503, 122639, 119551, 118989, 100822, 120586, 119063, 125354, 118834, 120716, 120684, 119598):
    try:
        x = requests.get(f"{MFAPI}/{code}", headers=UA, timeout=40)
        if x.status_code != 200:
            bad += 1
    except Exception:  # noqa: BLE001
        bad += 1
line(f"| MFapi 12 sample schemes, back to back | {'OK' if bad == 0 else 'PARTIAL'} | - | {bad} failed, {time.time() - t:.1f} s in total |")
probe("historical-mf-data release page", "https://github.com/captn3m0/historical-mf-data/releases/latest")

line("\n## AUM (AMFI)\n")
line(HEAD)
r = probe("AMFI average AUM page", "https://www.amfiindia.com/aum-data/average-aum")
if r:
    links = sorted(set(re.findall(r'href=["\']([^"\']+\.(?:xlsx?|csv|zip))["\']', r.text, re.I)))[:15]
    line(f"\nSpreadsheet links found on the page: {links or 'none (the page is probably built by scripts)'}\n")
    found = set(re.findall(r"""["'](https?://[^"'\s]*(?:aum|AUM|Aum)[^"'\s]*|/[A-Za-z0-9_/\-\.]*(?:aum|AUM|Aum)[A-Za-z0-9_/\-\.\?=&]*)["']""", r.text))
    for src in re.findall(r'<script[^>]+src=["\']([^"\']+)["\']', r.text)[:12]:
        try:
            js = requests.get(src if src.startswith("http") else "https://www.amfiindia.com" + src, headers=UA, timeout=40).text
            found |= set(re.findall(r"""["'](https?://[^"'\s]*(?:aum|AUM|Aum)[^"'\s]*|/[A-Za-z0-9_/\-\.]*(?:aum|AUM|Aum)[A-Za-z0-9_/\-\.\?=&]*)["']""", js))
        except Exception:  # noqa: BLE001
            pass
    line("Possible AUM data addresses found in the page and its scripts: " + (", ".join(sorted(found)[:25]) or "none") + "\n")

line("\n## Quotes for the top tiles\n")
line(HEAD)
last_close = lambda r: "last close " + str(r.json()["chart"]["result"][0]["indicators"]["quote"][0]["close"][-1])  # noqa: E731
for sym, nm in (("%5ENSEI", "Nifty 50"), ("%5EBSESN", "Sensex"), ("%5ENSEBANK", "Nifty Bank"), ("%5EGSPC", "S&P 500"),
                ("%5EIXIC", "Nasdaq Composite"), ("INR%3DX", "USD/INR"), ("GC%3DF", "Gold futures"), ("SI%3DF", "Silver futures")):
    probe(f"Yahoo chart {nm}", f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=5d&interval=1d", expect=last_close)
for sym, nm in (("^spx", "S&P 500"), ("^ndq", "Nasdaq 100"), ("usdinr", "USD/INR"), ("xauusd", "Gold")):
    probe(f"Stooq CSV {nm}", f"https://stooq.com/q/d/l/?s={sym}&i=d", expect=lambda r: "last row: " + r.text.strip().splitlines()[-1][:60])
probe("NSE allIndices (browser-like headers)", "https://www.nseindia.com/api/allIndices",
      headers={"Accept": "application/json", "Referer": "https://www.nseindia.com/"})

line("\n## Fund house sites (for holdings)\n")
line(HEAD)
for nm, url in (("HDFC", "https://www.hdfcfund.com"), ("ICICI Prudential", "https://www.icicipruamc.com"),
                ("SBI", "https://www.sbimf.com"), ("Axis", "https://www.axismf.com"), ("Kotak", "https://www.kotakmf.com"),
                ("Nippon India", "https://mf.nipponindiaim.com"), ("Aditya Birla Sun Life", "https://mutualfund.adityabirlacapital.com"),
                ("UTI", "https://www.utimf.com"), ("Tata", "https://www.tatamutualfund.com"), ("Mirae Asset", "https://www.miraeassetmf.co.in"),
                ("DSP", "https://www.dspim.com"), ("Franklin Templeton", "https://www.franklintempletonindia.com")):
    probe(nm, url, expect=lambda r: f"{len(re.findall('portfolio', r.text, re.I))} mentions of 'portfolio'; links: " + ", ".join(sorted(set(re.findall(r'href=["\']([^"\']*(?:portfolio|disclosure)[^"\']*)["\']', r.text, re.I)))[:4]))
line("\nSend this report back to Claude: it decides which of the AUM, quote and holdings jobs can be built next.")
with open("probe_report.md", "w", encoding="utf-8") as fh:
    fh.write("\n".join(OUT))
