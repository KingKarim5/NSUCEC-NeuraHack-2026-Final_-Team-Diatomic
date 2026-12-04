"""Command-line client for the running platform (stdlib only).

  python -m app.cli health
  python -m app.cli reset
  python -m app.cli scenario B          # or C, A, D, E, BC
  python -m app.cli ingest dma_metrics path/to/file.csv
  python -m app.cli queue
  python -m app.cli fault reports on    # temporal|hydraulic|reports|impact|fusion|db  on|off
  python -m app.cli audit > audit.csv

API_URL (default http://localhost:8000) and ADMIN_TOKEN are read from the environment.
"""
import json
import os
import sys
import urllib.error
import urllib.request

API = os.getenv("API_URL", "http://localhost:8000").rstrip("/")


def call(method, path, body=None, ctype="application/json"):
    data = None
    if body is not None:
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
    req = urllib.request.Request(API + path, data=data, method=method, headers={"Content-Type": ctype})
    if os.getenv("ADMIN_TOKEN"):
        req.add_header("X-Admin-Token", os.environ["ADMIN_TOKEN"])
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read().decode()
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        print(f"HTTP {e.code}", file=sys.stderr)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def print_queue(q):
    print(f"as_of {q['as_of']}  ingest={q['global_ingest_status']}  fallback={q['fallback']}  "
          f"degraded={q['degraded_dmas']}  cache={q.get('served_from_cache')}")
    print(f"{'#':>2} {'DMA':12} {'prio':>5} {'conf':>5} {'mode':18} rev  headline / next step")
    for it in q["items"]:
        print(f"{it['rank']:>2} {it['dma_id']:12} {it['priority']:5.1f} {it['confidence']:5.2f} {it['mode']:18} "
              f"{'YES' if it['review_required'] else ' - '}  {it['headline'][:60]}\n{'':52}-> {it['next_step']['action'][:80]}")


def main(argv):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    if not argv:
        print(__doc__)
        return 1
    cmd = argv[0]
    if cmd == "health":
        print(json.dumps(call("GET", "/ready"), indent=2))
    elif cmd == "reset":
        print(call("POST", "/api/admin/reset"))
    elif cmd == "scenario":
        res = call("POST", f"/api/scenarios/{argv[1].upper()}/apply")
        print(json.dumps(res, indent=2, ensure_ascii=False)[:4000])
        print_queue(call("GET", "/api/queue"))
    elif cmd == "ingest":
        entity, path = argv[1], argv[2]
        with open(path, "rb") as f:
            body = f.read()
        print(json.dumps(call("POST", f"/api/ingest/{entity}?source=cli:{os.path.basename(path)}", body,
                              "text/csv" if path.endswith(".csv") else "application/json"), indent=2, ensure_ascii=False))
    elif cmd == "queue":
        print_queue(call("GET", "/api/queue"))
    elif cmd == "fault":
        print(call("POST", "/api/admin/faults", {"name": argv[1], "on": argv[2] == "on"}))
    elif cmd == "audit":
        print(call("GET", "/api/audit/export.csv"))
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
