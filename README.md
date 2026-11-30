# Newham's Hidden Green Gap

**A map that finds the neighbourhoods cut off from parks by railways, rivers and
main roads — the ones straight-line maps miss — so a council knows where to add
green space first.**

Built for the [Geovation](https://geovation.uk/) / Ordnance Survey data sprint,
Challenge 2 (Green Infrastructure). Study area: the London Borough of Newham.

👉 **[Open the interactive deck](https://ahmedt987456321.github.io/newham-green-gap/)**
*(link works once GitHub Pages is enabled — see below)*

---

## The insight

Green-space access is normally measured in straight lines: draw a circle around
each park and count who falls inside. But people don't walk in straight lines —
they walk **around** railways, rivers and dual carriageways.

Measured by the real walking route instead of the crow flies:

| | Straight-line map | Real walk |
|---|---:|---:|
| Homes beyond a 5-minute walk of green space | **16%** | **26%** |

**1 in 10 neighbourhoods flip from "served" to "cut off."** They cluster in the
**Beckton / Gallions corridor**, boxed in by the A13, the DLR and the docks.

This is a **prototype** meant to start a conversation, not to allocate budgets.
It is directionally robust; the exact figures are not official statistics.

---

## What's in here

```
index.html            the interactive pitch deck (9 slides + map)
newham_bundle.json    the processed geometry the page reads
scripts/
  fetch.py            downloads the raw OpenStreetMap layers (Overpass)
  process.py          turns the raw layers into newham_bundle.json
  queries/*.ql        the four Overpass queries
```

## How it works

1. **Data** — accessible green space, the walking network and its barriers
   (rail, river, A-road), residential areas, and schools & care homes.
2. **Projection** — everything is projected to British National Grid
   (EPSG:27700) so distances are in real metres.
3. **Access** — for each 200 m cell, the walking distance to the nearest
   accessible green space, **with a penalty added for each major barrier the
   route must cross** (a routing proxy). This is compared to the naïve
   straight-line distance.
4. **Priority** — access gap × local need (residential + nearby vulnerable
   sites). The top cells are clustered into three priority zones.

## Reproduce it

Requires Python 3.9+ with `shapely` and `pyproj`:

```bash
pip install shapely pyproj
python scripts/fetch.py      # downloads raw OSM layers to scripts/raw/
python scripts/process.py    # writes newham_bundle.json
```

Then serve the folder and open it (the page fetches the JSON, so `file://`
won't work):

```bash
python -m http.server 8000
# visit http://localhost:8000
```

## View it live (GitHub Pages)

In the repo: **Settings → Pages → Build from branch → `main` / root**. The deck
is then served at `https://<user>.github.io/newham-green-gap/`.

## Using the real OS data

This prototype uses **open stand-ins** so it runs for anyone. To make it
decision-grade, swap in the Ordnance Survey layers:

| Prototype (OpenStreetMap) | Ordnance Survey equivalent |
|---|---|
| Parks / green space | **OS Open Greenspace** |
| Walking network & barriers | **OS Multi-modal Routing Network** (real walk-times) |
| Residential / built form | **OS MasterMap** |
| Flood & heat need | **OS Terrain 5** |
| Schools & care homes | **OS Points of Interest** |

Then weight "need" by population and deprivation (LSOA / IMD), and ground-truth
the top zone before recommending any spend.

## Data & licence

- Code: [MIT](LICENSE).
- Geographic data here is © OpenStreetMap contributors, licensed under the
  [Open Database Licence (ODbL)](https://opendatacommons.org/licenses/odbl/),
  used as open stand-ins for the OS premium layers. Figures are illustrative of
  the method, not official statistics.
