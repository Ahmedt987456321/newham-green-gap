"""
Fetch the raw OpenStreetMap layers for the Newham green-gap analysis.

Runs the four Overpass queries in scripts/queries/ and saves the responses to
scripts/raw/*.json, which process.py then turns into ../newham_bundle.json.

Overpass is a shared public service -- be patient and don't hammer it. If one
endpoint is busy (429/502/504) this retries the mirrors with backoff.

    python scripts/fetch.py
"""
import os, time, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
QDIR = os.path.join(HERE, "queries")
RAW  = os.path.join(HERE, "raw")
os.makedirs(RAW, exist_ok=True)

ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]
JOBS = {
    "newham_boundary.json": "newham_boundary.ql",
    "green.json":           "green.ql",
    "barriers.json":        "barriers.ql",
    "pois.json":            "pois.ql",
}

def run(ql_path):
    body = open(ql_path, "rb").read()
    for attempt in range(1, 5):
        for url in ENDPOINTS:
            try:
                req = urllib.request.Request(
                    url, data=body,
                    headers={"User-Agent": "newham-green-gap/1.0 (open-data prototype)"})
                with urllib.request.urlopen(req, timeout=240) as r:
                    data = r.read()
                if data[:1] == b"{":           # looks like JSON, not an error page
                    return data
            except (urllib.error.URLError, TimeoutError, OSError):
                pass
        wait = attempt * 15
        print(f"    busy, retrying in {wait}s ...")
        time.sleep(wait)
    raise SystemExit(f"Overpass unavailable for {ql_path}; try again later.")

for out, ql in JOBS.items():
    print(f"fetching {out} ...")
    data = run(os.path.join(QDIR, ql))
    open(os.path.join(RAW, out), "wb").write(data)
    print(f"    saved {len(data):,} bytes")

print("done. now run: python scripts/process.py")
