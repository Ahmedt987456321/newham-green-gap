import json, io, math, os
from collections import defaultdict
from shapely.geometry import shape, Polygon, MultiPolygon, LineString, Point, mapping, box
from shapely.ops import unary_union, polygonize, nearest_points, transform
from shapely.strtree import STRtree
from pyproj import Transformer

HERE = os.path.dirname(os.path.abspath(__file__))
RAW  = os.path.join(HERE, "raw")                       # raw Overpass responses (from fetch.py)
OUT  = os.path.join(HERE, "..", "newham_bundle.json")  # the bundle the web page reads
load = lambda f: json.load(io.open(os.path.join(RAW, f), encoding="utf-8"))

fwd = Transformer.from_crs(4326, 27700, always_xy=True).transform   # lon,lat -> E,N (m)
inv = Transformer.from_crs(27700, 4326, always_xy=True).transform
to_m = lambda g: transform(fwd, g)
to_ll = lambda g: transform(inv, g)

# ---------- boundary ----------
bd = load("newham_boundary.json")["elements"][0]
lines = []
for m in bd["members"]:
    if m.get("type") == "way" and "geometry" in m and m.get("role") in ("outer", "inner", ""):
        lines.append(LineString([(p["lon"], p["lat"]) for p in m["geometry"]]))
polys = list(polygonize(unary_union(lines)))
boundary = max(polys, key=lambda p: p.area)   # outer borough polygon (lon/lat)
boundary_m = to_m(boundary)
print("boundary area km2", round(boundary_m.area/1e6, 2))

# ---------- green space ----------
PUBLIC_LEIS = {"park","nature_reserve","recreation_ground","common","village_green"}
PUBLIC_LU   = {"recreation_ground","village_green","forest","grass","meadow"}
gs = load("green.json")["elements"]
green_m = []
for e in gs:
    if "geometry" not in e: continue
    t = e.get("tags", {})
    leis, lu = t.get("leisure"), t.get("landuse")
    if t.get("access") in ("private","no"): continue
    pts = [(p["lon"], p["lat"]) for p in e["geometry"]]
    if len(pts) < 4: continue
    try: poly = Polygon(pts)
    except Exception: continue
    if not poly.is_valid: poly = poly.buffer(0)
    if poly.is_empty: continue
    pm = to_m(poly); a = pm.area
    keep = False
    if leis in PUBLIC_LEIS: keep = a >= 1000        # public leisure >= 0.1 ha
    elif lu in PUBLIC_LU and leis != "garden": keep = a >= 2000   # grass/forest >= 0.2 ha
    if keep and pm.is_valid and not pm.is_empty:
        green_m.append((pm, a))
# clip to boundary, dissolve touching pieces
green_union = unary_union([g.intersection(boundary_m) for g, _ in green_m if g.intersects(boundary_m)])
if green_union.geom_type == "Polygon": green_parts = [green_union]
else: green_parts = [p for p in green_union.geoms if p.area > 500]
print("accessible green patches", len(green_parts), "total ha", round(sum(p.area for p in green_parts)/1e4,1))
green_tree = STRtree(green_parts)

# ---------- barriers + residential ----------
bar = load("barriers.json")["elements"]
barrier_lines = []; res_polys = []
barrier_disp = []   # (kind, shapely line in meters) for display
for e in bar:
    if "geometry" not in e: continue
    t = e.get("tags", {})
    pts = [(p["lon"], p["lat"]) for p in e["geometry"]]
    if t.get("landuse") == "residential":
        if len(pts) >= 4:
            try:
                p = Polygon(pts); p = p if p.is_valid else p.buffer(0)
                if not p.is_empty: res_polys.append(to_m(p))
            except Exception: pass
    else:  # railway / waterway / major road => barrier line
        if len(pts) >= 2:
            lm = to_m(LineString(pts))
            barrier_lines.append(lm)
            if "railway" in t: kind = "rail"
            elif "waterway" in t: kind = "water"
            else: kind = "road"
            barrier_disp.append((kind, lm))
res_union = unary_union(res_polys).intersection(boundary_m) if res_polys else None
barrier_tree = STRtree(barrier_lines)
print("barrier lines", len(barrier_lines), "residential ha", round((res_union.area/1e4) if res_union else 0,1))

# ---------- vulnerable POIs ----------
po = load("pois.json")["elements"]
pois = []
for e in po:
    if "center" in e: lon, lat = e["center"]["lon"], e["center"]["lat"]
    elif e.get("type") == "node": lon, lat = e["lon"], e["lat"]
    elif "geometry" in e:
        xs = [p["lon"] for p in e["geometry"]]; ys = [p["lat"] for p in e["geometry"]]
        lon, lat = sum(xs)/len(xs), sum(ys)/len(ys)
    else: continue
    pm = to_m(Point(lon, lat))
    if not boundary_m.contains(pm): continue
    t = e.get("tags", {})
    kind = t.get("amenity") or t.get("social_facility") or "care"
    pois.append({"lon": lon, "lat": lat, "pm": pm, "name": t.get("name",""), "kind": kind})
poi_tree = STRtree([p["pm"] for p in pois])
print("vulnerable POIs inside borough", len(pois))

# ---------- grid ----------
CELL = 200.0
STD  = 400.0       # 5-min walk accessible-greenspace standard (m)
PEN  = 500.0       # metres added per barrier crossed (detour proxy)
minx, miny, maxx, maxy = boundary_m.bounds
cells = []
y = miny
while y < maxy:
    x = minx
    while x < maxx:
        c = Point(x + CELL/2, y + CELL/2)
        if boundary_m.contains(c):
            cells.append(c)
        x += CELL
    y += CELL
print("grid cells", len(cells))

def access(c):
    # nearest few greenspaces by straight dist
    idxs = green_tree.query_nearest(c, return_distance=False, all_matches=True)
    cand = list(idxs) if hasattr(idxs,'__iter__') else [idxs]
    # also add a broader candidate set: nearest 12 by centroid
    dists = sorted(range(len(green_parts)), key=lambda i: c.distance(green_parts[i]))[:12]
    cand = set(cand) | set(dists)
    d_naive = min(c.distance(green_parts[i]) for i in cand)
    best = 1e9
    for i in cand:
        gp = green_parts[i]
        np_pt = nearest_points(c, gp)[1]
        seg = LineString([c, np_pt])
        d = c.distance(gp)
        # count barrier crossings
        bidx = barrier_tree.query(seg)
        cross = 0
        for bi in bidx:
            if seg.crosses(barrier_lines[bi]) or seg.intersects(barrier_lines[bi]):
                cross += 1
        eff = d + PEN*min(cross,3)
        if eff < best: best = eff
    return d_naive, best

def vuln(c):
    idx = poi_tree.query(c.buffer(400))
    return sum(1 for i in idx if c.distance(pois[i]["pm"]) <= 400)

rows = []
for c in cells:
    dn, db = access(c)
    isres = bool(res_union and res_union.contains(c))
    v = vuln(c)
    rows.append({"c": c, "dn": dn, "db": db, "res": isres, "v": v})

# normalise need & priority
maxv = max((r["v"] for r in rows), default=0) or 1
for r in rows:
    need = (0.55 + 0.45*(r["v"]/maxv)) if r["res"] else 0.12  # residential cells carry need; vuln boosts
    r["need"] = need
    gap = max(0.0, r["db"] - STD)
    r["gap"] = gap
dbmax = max((r["gap"] for r in rows), default=1) or 1
for r in rows:
    r["gapN"] = r["gap"]/dbmax
    r["prio"] = r["gapN"]*r["need"]

# headline stats
res_rows = [r for r in rows if r["res"]]
flip = [r for r in res_rows if r["dn"] <= STD and r["db"] > STD]
beyond_naive = [r for r in res_rows if r["dn"] > STD]
beyond_bar   = [r for r in res_rows if r["db"] > STD]
stats = {
  "cells": len(rows), "res_cells": len(res_rows),
  "pct_beyond_naive": round(100*len(beyond_naive)/len(res_rows),1),
  "pct_beyond_barrier": round(100*len(beyond_bar)/len(res_rows),1),
  "flip_cells": len(flip),
  "pct_flip": round(100*len(flip)/len(res_rows),1),
  "green_ha": round(sum(p.area for p in green_parts)/1e4,1),
  "green_pct": round(100*sum(p.area for p in green_parts)/boundary_m.area,1),
  "area_km2": round(boundary_m.area/1e6,2),
}
print("STATS", json.dumps(stats))

# ---------- top-3 priority zones (greedy, 600m apart) ----------
pr = sorted(res_rows, key=lambda r: -r["prio"])
zones = []
for r in pr:
    if all(r["c"].distance(z["c"]) > 600 for z in zones):
        ll = to_ll(r["c"])
        # nearest POI name
        nn = ""
        if pois:
            j = min(range(len(pois)), key=lambda i: r["c"].distance(pois[i]["pm"]))
            nn = pois[j]["name"] or pois[j]["kind"]
        zones.append({"c": r["c"], "lon": ll.x, "lat": ll.y, "prio": r["prio"],
                      "db": int(r["db"]), "dn": int(r["dn"]), "v": r["v"], "near": nn})
    if len(zones) == 3: break
for i,z in enumerate(zones,1):
    print(f"ZONE {i}: ({z['lat']:.4f},{z['lon']:.4f}) barrier-dist {z['db']}m naive {z['dn']}m vuln {z['v']} near '{z['near']}'")

# ---------- export in projected metres (EPSG:27700) for bespoke SVG ----------
# origin at borough min corner so numbers are small; y kept as northing (flip in SVG)
OX, OY = minx, miny
def ring_m(coords):   # list of (E,N) -> [[x,y]...] ints relative to origin
    return [[int(round(x-OX)), int(round(y-OY))] for x, y in coords]

def poly_m(pm):
    pm = pm.simplify(6)
    out = []
    geoms = pm.geoms if pm.geom_type == "MultiPolygon" else [pm]
    for g in geoms:
        rings = [ring_m(g.exterior.coords)]
        for h in g.interiors: rings.append(ring_m(h.coords))
        out.append(rings)
    return out   # list of polygons, each a list of rings

green_fc = [{"ha":round(p.area/1e4,2),"p":poly_m(p)} for p in green_parts if p.area>800]

cell_feats = []
for r in rows:
    cx, cy = r["c"].x, r["c"].y
    cell_feats.append({
        "x":int(round(cx-OX)),"y":int(round(cy-OY)),
        "dn":int(r["dn"]),"db":int(r["db"]),"res":1 if r["res"] else 0,
        "v":r["v"],"need":round(r["need"],2),"prio":round(r["prio"],3),
        "gapN":round(r["gapN"],3)})

bnd_m = poly_m(boundary_m.simplify(10))
barr_m = []
for kind, lm in barrier_disp:
    cl = lm.intersection(boundary_m)
    if cl.is_empty: continue
    geoms = cl.geoms if cl.geom_type.startswith("Multi") else [cl]
    for g in geoms:
        if g.geom_type != "LineString" or g.length < 70: continue
        barr_m.append({"k":kind,"l":ring_m(g.simplify(10).coords)})

poi_m = [{"name":p["name"],"kind":p["kind"],
          "x":int(round(p["pm"].x-OX)),"y":int(round(p["pm"].y-OY))} for p in pois]
zone_m = [{"n":i+1,"db":z["db"],"dn":z["dn"],"v":z["v"],"near":z["near"],
           "prio":round(z["prio"],3),
           "x":int(round(z["c"].x-OX)),"y":int(round(z["c"].y-OY))} for i,z in enumerate(zones)]

W = int(round(maxx-OX)); H = int(round(maxy-OY))
bundle = {"stats":stats,"w":W,"h":H,"cell":CELL,"std":STD,"pen":PEN,
          "boundary":bnd_m,"green":green_fc,"grid":cell_feats,
          "barriers":barr_m,"pois":poi_m,"zones":zone_m}
json.dump(bundle, open(OUT, "w"), separators=(",", ":"))
print("extent m", W, H, "barriers", len(barr_m))
print("bundle bytes", os.path.getsize(OUT))
