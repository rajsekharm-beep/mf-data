"""Append the latest NAV of every in-scope scheme from AMFI's NAVAll.txt. Safe to run many times a day."""
import argparse
import datetime as dt
import os
import sys

from common import (AMFI_NAV, compact, http_get, in_scope, last_date, load_json, parse_navall, save_json, write_index)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="data_repo")
    ap.add_argument("--min-rows", type=int, default=3000, help="safety check: refuse to run on a broken AMFI file")
    a = ap.parse_args()
    root = a.root
    rows = parse_navall(http_get(AMFI_NAV).text)
    scope = [r for r in rows if in_scope(r["name"])]
    if len(scope) < a.min_rows:
        sys.exit(f"AMFI file looks wrong ({len(scope)} in-scope rows). Not touching the data.")
    spans = load_json(os.path.join(root, "_state", "spans.json"), {})
    flags = load_json(os.path.join(root, "_state", "flags.json"), [])
    added = corrected = new = 0
    for r in scope:
        if not r["nav"] or not r["date"]:
            continue
        p = os.path.join(root, "nav", f"{r['code']}.json")
        obj = load_json(p)
        if obj is None:
            obj = compact([(r["date"], r["nav"])])
            new += 1
        else:
            ld = last_date(obj)
            if r["date"] > ld:
                prev = obj["v"][-1]
                if prev > 0 and abs(r["nav"] / prev - 1) > 0.35:
                    flags.append([r["code"], r["date"].isoformat(), round(r["nav"] / prev - 1, 3)])
                f = dt.date.fromisoformat(obj["f"])
                obj["t"].append((r["date"] - f).days)
                obj["v"].append(round(r["nav"], 4))
                added += 1
            elif r["date"] == ld and abs(obj["v"][-1] - r["nav"]) > 1e-9:
                obj["v"][-1] = round(r["nav"], 4)  # late revision of the same day
                corrected += 1
            else:
                spans.setdefault(str(r["code"]), [obj["f"], ld.isoformat()])
                continue
        save_json(p, obj)
        spans[str(r["code"])] = [obj["f"], last_date(obj).isoformat()]
    nav_to = max((r["date"] for r in scope if r["date"]), default=None)
    n = write_index(root, scope, spans, nav_to.isoformat() if nav_to else "")
    save_json(os.path.join(root, "_state", "spans.json"), spans)
    save_json(os.path.join(root, "_state", "flags.json"), flags[-2000:])
    save_json(os.path.join(root, "_state", "daily.json"),
              {"run": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "nav_to": str(nav_to),
               "added": added, "corrected": corrected, "new_schemes": new, "index_rows": n})
    print(f"nav_to={nav_to} added={added} corrected={corrected} new={new} index={n}")


if __name__ == "__main__":
    main()
