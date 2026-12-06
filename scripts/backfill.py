"""Resumable history download: the full NAV history of every in-scope scheme, via MFapi, politely paced.

Runs from the 'backfill' workflow. It stops before GitHub's 6-hour job limit, saves its progress, and the
workflow starts itself again until nothing is left.
"""
import argparse
import datetime as dt
import os
import sys
import time

from common import (AMFI_NAV, MFAPI, compact, find_jumps, github_output, http_get, in_scope, last_date,
                    load_json, parse_navall, save_json, write_index)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="data_repo")
    ap.add_argument("--budget-min", type=float, default=330, help="stop after this many minutes")
    ap.add_argument("--rate", type=float, default=2.0, help="requests per second")
    ap.add_argument("--limit", type=int, default=0, help="stop after N schemes (testing)")
    ap.add_argument("--min-rows", type=int, default=3000)
    a = ap.parse_args()
    root = a.root
    rows = parse_navall(http_get(AMFI_NAV).text)
    scope = [r for r in rows if in_scope(r["name"])]
    if len(scope) < a.min_rows:
        sys.exit(f"AMFI file looks wrong ({len(scope)} in-scope rows). Stopping.")
    sp = os.path.join(root, "_state")
    state = load_json(os.path.join(sp, "backfill.json"), {"done": [], "failed": {}})
    spans = load_json(os.path.join(sp, "spans.json"), {})
    flags = load_json(os.path.join(sp, "flags.json"), [])
    done = set(state["done"])
    todo = [r for r in scope if r["code"] not in done]
    print(f"{len(scope)} in scope, {len(done)} done, {len(todo)} to do")
    start, n = time.time(), 0
    for r in todo:
        if time.time() - start > a.budget_min * 60 or (a.limit and n >= a.limit):
            break
        code = r["code"]
        try:
            j = http_get(f"{MFAPI}/{code}", tries=3).json()
            pts = []
            for x in j.get("data", []):
                try:
                    pts.append((dt.datetime.strptime(x["date"], "%d-%m-%Y").date(), float(x["nav"])))
                except (ValueError, KeyError):
                    continue
            obj = compact(pts)
            if obj is None or len(obj["v"]) < 2:
                state["failed"][str(code)] = "no usable NAV history"
            else:
                save_json(os.path.join(root, "nav", f"{code}.json"), obj)
                spans[str(code)] = [obj["f"], last_date(obj).isoformat()]
                for jump in find_jumps(sorted(set(pts)))[:5]:
                    flags.append([code] + jump)
                state["failed"].pop(str(code), None)
            done.add(code)
        except Exception as e:  # noqa: BLE001
            state["failed"][str(code)] = str(e)[:120]
            tries = state.setdefault("tries", {})
            tries[str(code)] = tries.get(str(code), 0) + 1
            if tries[str(code)] >= 3:       # give up after 3 attempts so the rounds can finish; see _state/backfill.json
                done.add(code)
        n += 1
        if n % 200 == 0:
            state["done"] = sorted(done)
            save_json(os.path.join(sp, "backfill.json"), state)
            save_json(os.path.join(sp, "spans.json"), spans)
            print(f"  {n} fetched this run, {len(done)}/{len(scope)} total, {len(state['failed'])} failed")
        time.sleep(1.0 / a.rate)
    state["done"] = sorted(done)
    remaining = len([r for r in scope if r["code"] not in done])
    nav_to = max((r["date"] for r in scope if r["date"]), default=None)
    count = write_index(root, scope, spans, nav_to.isoformat() if nav_to else "")
    save_json(os.path.join(sp, "backfill.json"), state)
    save_json(os.path.join(sp, "spans.json"), spans)
    save_json(os.path.join(sp, "flags.json"), flags[-2000:])
    print(f"this run: {n} schemes; remaining: {remaining}; failed: {len(state['failed'])}; index rows: {count}")
    github_output("remaining", remaining)


if __name__ == "__main__":
    main()
