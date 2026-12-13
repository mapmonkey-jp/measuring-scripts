"""Raw open data -> plain arrays, cached in one folder (DETOUR_CACHE, default ~/.cache/mapmonkey02).
    roads()      OpenStreetMap (Geofabrik's Japan extract): every way a car could use, with the tags that decide whether it may
    cells()      2020 census, 1 km cells: people, and the middle of the fullest 250 m cell in each
    Places()     the municipalities (MLIT, N03 2026): which share a border, which is land, where the town halls of OSM lie
Terms of each source: README.md."""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

CACHE = Path(os.environ.get("DETOUR_CACHE", Path.home() / ".cache/mapmonkey02"))
PBF = "https://download.geofabrik.de/asia/japan/japan-latest.osm.pbf"
CENSUS = "https://www.e-stat.go.jp/gis/statmap-search/data?statsId={table}&code={code}&downloadType=2"
N03 = "https://nlftp.mlit.go.jp/ksj/gml/data/N03/N03-2026/N03-20260101_{pref:02d}_GML.zip"


def get(url, path, tries=4):
    """The file at url, kept at path; None when the server has none."""
    none = path.with_suffix(".none")
    if path.exists():
        return path
    if none.exists():
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "road-detour/1.0"}), timeout=120) as r:
                tmp = path.with_suffix(".part")
                with open(tmp, "wb") as f:
                    while b := r.read(1 << 20):
                        f.write(b)
            tmp.rename(path)
            return path
        except urllib.error.HTTPError as e:
            if e.code == 404:
                none.touch()
                return None
            err = e
        except OSError as e:
            err = e
        time.sleep(2 ** i)
    raise SystemExit(f"{url}: {err}")


# ---------- distance on the GRS80 ellipsoid ----------
A, F = 6378137.0, 1 / 298.257222101
E2 = F * (2 - F)


def metres(lon0, lat0, lon1, lat1):
    """Length of the straight line between points (degrees), with the radii of curvature at the middle latitude: within 1 m over 100 km."""
    m = np.radians((lat0 + lat1) / 2)
    w = 1 - E2 * np.sin(m) ** 2
    x = np.radians(lon1 - lon0) * A / np.sqrt(w) * np.cos(m)
    y = np.radians(lat1 - lat0) * A * (1 - E2) / w ** 1.5
    return np.hypot(x, y)


# ---------- OpenStreetMap ----------
CLASSES = ["motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "living_street", "road", "service", "track", "ferry"]
NAMED = {"hamlet", "village", "town", "suburb", "quarter", "neighbourhood", "isolated_dwelling"}
CLS = {c: i for i, c in enumerate(CLASSES)}
CLS.update({c + "_link": i for c, i in list(CLS.items())[:5]})
SERVICE, TRACK, FERRY = CLS["service"], CLS["track"], CLS["ferry"]
ACCESS = ("motorcar", "motor_vehicle", "vehicle", "access")                    # the most exact tag wins
DENY = {"no", "private", "agricultural", "forestry", "agricultural;forestry", "forestry;agricultural", "delivery", "customers", "permit", "military", "emergency", "bus", "psv",
        "official", "employees", "residents", "staff", "authorized", "restricted"}
NARROW = {"parking_aisle", "driveway", "emergency_access"}                     # kinds of service road that lead nowhere else
SHUT = {"bollard", "block", "jersey_barrier", "log", "debris", "chain", "cycle_barrier", "motorcycle_barrier", "stile", "horse_stile", "kissing_gate", "turnstile",
        "full-height_turnstile", "planter", "bar", "rope", "wicket_gate", "spikes", "barrier_board", "tank_trap", "rubble"}
GATE = {"gate", "lift_gate", "swing_gate", "sliding_gate", "yes"}
PAVED = re.compile(r"asphalt|paved$|^paved|concrete")
COLD = re.compile(r"(?i)winter|snow|\b(oct|nov|dec|jan|feb|mar)\b.*-.*\b(dec|jan|feb|mar|apr|may|jun)\b")


def verdict(tags):
    """0 = nothing said, 1 = a car may, 2 = a car may not."""
    for k in ACCESS:
        v = tags.get(k)
        if v:
            return 2 if v.strip().lower() in DENY else 1
    return 0


def cold(tags):
    """A closure in winter is written on it."""
    for t in tags:
        if t.k.endswith(":conditional") and t.k.split(":")[0] in ACCESS and t.v.lstrip().lower().startswith(("no", "private")) and COLD.search(t.v):
            return True
    return tags.get("seasonal", "no") not in ("no", "all_year") or tags.get("winter_closed", "no") != "no"


def scan(pbf):
    import osmium
    fp = osmium.FileProcessor(str(pbf)).with_locations().with_filter(osmium.filter.KeyFilter("highway", "route", "barrier", "amenity", "office", "access", "motor_vehicle", "place"))
    way, refs, xy, gates, halls, spots, text = [], [], [], [], [], [], {"": 0}
    size = [0]
    hall = re.compile(r"(市|区|町|村)役(所|場)")
    for o in fp:
        t = o.tags
        if o.is_node():
            b, v = t.get("barrier"), verdict(t)
            kind = 0 if b is None and v < 2 else 3 if v == 2 and (b or "highway" not in t) else 1 if b in SHUT and v != 1 else 2 if b in GATE else 0
            if kind or (b and cold(t)):
                gates.append((o.id, kind, cold(t)))
            if t.get("place") in NAMED and "name" in t:
                spots.append((t["name"], t["place"], o.lon, o.lat))
        elif o.is_way() and len(o.nodes) > 1:
            h, ferry = t.get("highway"), t.get("route") == "ferry"
            c = CLS.get(h) if h else FERRY if ferry else None
            if c is not None and t.get("area") != "yes":
                one = t.get("oneway", "")
                one = 1 if one in ("yes", "1", "true") else -1 if one in ("-1", "reverse") else 0 if one else int(h == "motorway" or t.get("junction") in ("roundabout", "circular"))
                name, ref = t.get("name", ""), t.get("ref", "")
                way.append((o.id, c, verdict(t), one, t.get("service") in NARROW, t.get("tracktype") == "grade1" or bool(PAVED.search(t.get("surface", ""))),
                            "林道" in name or "林道" in t.get("alt_name", ""), cold(t), t.get("tunnel", "no") != "no", t.get("toll") == "yes",
                            text.setdefault(name, len(text)), text.setdefault(ref, len(text))))
                n = [(r.ref, r.x, r.y) for r in o.nodes if r.location.valid()]
                refs.extend(r for r, _, _ in n)
                xy.extend(v for _, x, y in n for v in (x, y))
                size.append(len(refs))
        if (t.get("amenity") == "townhall" or "office" in t) and hall.search(t.get("name", "") + t.get("official_name", "") + t.get("alt_name", "")):
            if o.is_node():
                halls.append((t.get("name", ""), o.lon, o.lat))
            elif o.is_way():
                p = [(r.lon, r.lat) for r in o.nodes if r.location.valid()]
                halls.append((t.get("name", ""), *np.mean(p, 0).tolist()))
            else:
                halls.append((t.get("name", ""), None, next((m.ref for m in o.members if m.type == "w"), None)))      # a building of several outlines: filled in below
    late = {h[2]: i for i, h in enumerate(halls) if h[1] is None and h[2]}
    if late:
        for w in osmium.FileProcessor(str(pbf)).with_locations().with_filter(osmium.filter.IdFilter(late)):
            if w.is_way() and w.id in late:
                halls[late[w.id]] = (halls[late[w.id]][0], *np.mean([(r.lon, r.lat) for r in w.nodes], 0).tolist())
    return way, refs, xy, size, gates, [h for h in halls if h[1] is not None], spots, list(text)


COLUMNS = ["id", "cls", "may", "oneway", "narrow", "paved", "rindo", "cold", "tunnel", "toll", "name", "ref"]


def roads(pbf=None):
    """{"way": table of COLUMNS, "start": first node of each way, "node": node number of every point of every way, "lon", "lat", "gate": node number, kind, cold, "text", "halls", "spots" (names of settlements), "stamp"}."""
    import osmium
    pbf = Path(pbf) if pbf else get(PBF, CACHE / "osm/japan.osm.pbf")
    out = CACHE / f"roads-{pbf.stem.split('.')[0]}.npz"
    if not out.exists():
        t0 = time.time()
        way, refs, xy, size, gates, halls, spots, text = scan(pbf)
        refs, xy, way = np.array(refs, np.int64), np.array(xy, np.int32).reshape(-1, 2), np.array(way, np.int64)
        ids, first, node = np.unique(refs, return_index=True, return_inverse=True)
        g = np.array(gates, np.int64).reshape(-1, 3)
        k = np.searchsorted(ids, g[:, 0])
        g = np.column_stack([k, g[:, 1:]])[(k < len(ids)) & (ids[np.minimum(k, len(ids) - 1)] == g[:, 0])]
        stamp = osmium.io.Reader(str(pbf)).header().get("osmosis_replication_timestamp")
        np.savez(out, way=way, start=np.array(size), node=node.astype(np.int32), lon=xy[first, 0] / 1e7, lat=xy[first, 1] / 1e7, gate=g, text=np.array(json.dumps(text)), halls=np.array(json.dumps(halls)), spots=np.array(json.dumps(spots)), stamp=np.array(stamp))
        print(f"roads: {len(way):,} ways, {len(ids):,} points, {len(g):,} gates and bollards, {len(halls):,} town halls, data of {stamp} ({time.time() - t0:.0f} s)", flush=True)
    z = np.load(out)
    r = {k: z[k] for k in z.files}
    r.update(text=json.loads(str(r["text"])), halls=json.loads(str(r["halls"])), spots=json.loads(str(r["spots"])), stamp=str(r["stamp"]))
    return r


# ---------- people ----------
def _table(table, code, keep):
    p = get(CENSUS.format(table=table, code=code), CACHE / "estat" / f"{table}-{code}.zip")
    if p is None or not zipfile.is_zipfile(p):
        return []
    z = zipfile.ZipFile(p)
    raw = z.read(z.namelist()[0])
    try:
        rows = raw.decode("cp932").splitlines()
    except UnicodeDecodeError:
        rows = raw.decode("utf-8-sig").splitlines()
    i = rows[0].split(",").index(table + "001")
    assert rows[1].split(",")[i].strip("　 ") in ("人口（総数）", "人口総数"), rows[1][:80]
    return [(int(r[0]), int(r[i])) for r in (x.split(",") for x in rows[2:]) if r[0]]


def mesh_middle(code, digits):
    """Longitude and latitude of the middle of mesh cells (8 digits = 1 km, 10 digits = 250 m)."""
    d = [(code // 10 ** (digits - 1 - i)) % 10 for i in range(digits)]
    lat, lon = (d[0] * 10 + d[1]) / 1.5 + d[4] / 12 + d[6] / 120, 100 + d[2] * 10 + d[3] + d[5] / 8 + d[7] / 80
    h, w = 1 / 120, 1 / 80
    for k in d[8:]:
        h, w = h / 2, w / 2
        lat, lon = lat + (k > 2) * h, lon + ((k - 1) % 2) * w
    return lon + w / 2, lat + h / 2


TOTAL = 126_146_099      # the census's own total, 1 October 2020


def cells():
    """Every inhabited 1 km cell: code, people, its middle (lon, lat) and the middle of its fullest 250 m cell (lon, lat)."""
    out = CACHE / "cells.npz"
    if not out.exists():
        codes = [f"{p}{u}" for p in range(30, 69) for u in range(22, 55)]
        with ThreadPoolExecutor(6) as ex:
            km = np.array([r for t in ex.map(lambda c: _table("T001140", c, 8), codes) for r in t], np.int64)
            have = sorted({str(c)[:4] for c in km[:, 0]})
            q = np.array([r for t in ex.map(lambda c: _table("T001142", c, 10), have) for r in t], np.int64)
        km = km[np.argsort(km[:, 0])]
        assert km[:, 1].sum() == TOTAL, (km[:, 1].sum(), TOTAL)
        lon, lat = mesh_middle(km[:, 0], 8)
        i = np.searchsorted(km[:, 0], q[:, 0] // 100)
        ok = (i < len(km)) & (km[np.minimum(i, len(km) - 1), 0] == q[:, 0] // 100)
        q, i = q[ok], i[ok]
        qlon, qlat = mesh_middle(q[:, 0], 10)
        o = np.lexsort((metres(qlon, qlat, lon[i], lat[i]), -q[:, 1], i))      # the fullest first, then the nearest to the middle
        first = o[np.unique(i[o], return_index=True)[1]]
        fl, fa = lon.copy(), lat.copy()
        fl[i[first]], fa[i[first]] = qlon[first], qlat[first]
        np.savez(out, code=km[:, 0], people=km[:, 1], lon=lon, lat=lat, full_lon=fl, full_lat=fa)
        print(f"cells: {len(km):,} with {km[:, 1].sum():,} people; {len(km) - len(first):,} without a 250 m record", flush=True)
    z = np.load(out)
    return {k: z[k] for k in z.files}


# ---------- municipalities ----------
PX = 1600                                                  # one 1-degree by 2/3-degree sheet of the land picture: about 57 m by 46 m


def municipalities():
    """{"code", "name", "pref"} lists, "pairs" that share a border line, and the land as pictures (sheet -> number of the municipality + 1, 0 = sea, 9999 = land of none). 政令指定都市 are one; 東京23区 are 23."""
    from PIL import Image, ImageDraw
    out = CACHE / "municipalities.npz"
    if not out.exists():
        info, edge, sheets = {}, {}, {}
        for pref in range(1, 48):
            z = zipfile.ZipFile(get(N03.format(pref=pref), CACHE / "n03" / f"{pref:02d}.zip"))
            for f in json.loads(z.read(next(n for n in z.namelist() if n.endswith(".geojson"))))["features"]:
                p = f["properties"]
                c = p["N03_007"]
                if c and "所属未定地" not in (p["N03_004"] or ""):
                    if p["N03_004"] and p["N03_005"] and p["N03_004"].endswith("市"):
                        c = f"{p['N03_001']}{p['N03_004']}"        # a ward of a 政令指定都市 counts as its city
                    info.setdefault(c, (p["N03_004"], p["N03_001"], p["N03_003"] or ""))
                rings = f["geometry"]["coordinates"]
                rings = rings if f["geometry"]["type"] == "Polygon" else [r for q in rings for r in q]
                if c in info:
                    for r in rings:
                        a = np.round(np.array(r) * 1e8).astype(np.int64)
                        for q, s in zip(map(tuple, a[:-1].tolist()), map(tuple, a[1:].tolist())):
                            edge.setdefault((q, s) if q < s else (s, q), set()).add(c)
                a = np.array(rings[0])
                for sx in range(int(a[:, 0].min()), int(a[:, 0].max()) + 1):
                    for sy in range(int(a[:, 1].min() * 1.5), int(a[:, 1].max() * 1.5) + 1):
                        im = Image.new("1", (PX, PX))
                        dr = ImageDraw.Draw(im)
                        for j, r in enumerate(rings):
                            b = np.array(r)
                            dr.polygon([tuple(v) for v in np.column_stack([(b[:, 0] - sx) * PX, (b[:, 1] * 1.5 - sy) * PX]).tolist()], fill=int(j == 0))
                        k = f"{sx}_{sy}"
                        sheets[k] = np.where(np.array(im), list(info).index(c) + 1 if c in info else 9999, sheets.get(k, 0)).astype(np.uint16)
            print("municipalities", pref, len(info), flush=True)
        pairs = sorted({tuple(sorted(v)) for v in edge.values() if len(v) == 2} | {(a, b) for v in edge.values() if len(v) > 2 for a in v for b in v if a < b})
        np.savez_compressed(out, info=np.array(json.dumps([[c, *v] for c, v in info.items()])), pairs=np.array(json.dumps(pairs)), **sheets)
    z = np.load(out)
    info = json.loads(str(z["info"]))
    return {"code": [i[0] for i in info], "name": [i[1] for i in info], "pref": [i[2] for i in info], "county": [i[3] for i in info],
            "pairs": json.loads(str(z["pairs"])), "land": {k: z[k] for k in z.files if "_" in k}}


if __name__ == "__main__":
    print(*mesh_middle(np.array([53394611]), 8), *mesh_middle(np.array([5339461144]), 10))
    if len(sys.argv) > 1:
        roads(sys.argv[1])
