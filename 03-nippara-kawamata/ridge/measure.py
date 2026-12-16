# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy", "scipy", "numba", "osmium", "pillow"]
# ///
"""One pair of places with a ridge between them, measured in full (../definitions.md, fixed first; the yardstick is the one of "close in a straight line, far by road").
    uv run measure.py            # raw data -> result.json and ../tables.md (a few minutes; the first run downloads about 3 GB)
    uv run measure.py check      # self-checks only
read.py and graph.py are the unchanged files of that earlier measurement. Elevation: 国土地理院 標高タイル (dem_png, zoom 14, 10 m mesh)."""
import json
import math
import sys
import time
import urllib.error
import urllib.request
from functools import lru_cache
from pathlib import Path

import numpy as np
import read
from graph import Network
from read import CLASSES, metres

HERE = Path(__file__).resolve().parent
BOX = (138.2, 35.2, 140.6, 36.6)                         # the piece of the road map that is used (definitions: 140.2; two stations of the comparison lie east of that)
CELLS = {"a": 53396013, "b": 53396096}                   # 1 km census cells: 日原 (東京都奥多摩町), 川俣 (埼玉県秩父市)
TOWNS = {"a": "奥多摩町", "b": "秩父市"}
EARLIER = {"air": 8.61, "road": 69.4}                    # the earlier measurement of the same pair, km
FOOT = {"track", "path", "footway", "steps", "bridleway", "cycleway", "pedestrian", "corridor"}
FOOTNO = {"no", "private", "use_sidepath", "customers", "permit", "military", "forestry", "agricultural"}
TOKYO = (139.7671, 35.6812)
STATIONS = ["平塚", "大磯", "二宮", "国府津", "小田原", "熊谷", "土浦", "成田", "小山", "古河"]
SIDE, SAME = 20_000.0, 10_000.0


# ---------- elevation ----------
@lru_cache(4096)
def tile(x, y, z=14):
    """One elevation tile in metres (NaN = no value). https://maps.gsi.go.jp/development/demtile.html"""
    from PIL import Image
    p = read.get(f"https://cyberjapandata.gsi.go.jp/xyz/dem_png/{z}/{x}/{y}.png", read.CACHE / "dem" / f"{z}-{x}-{y}.png")
    if p is None:
        return np.full((256, 256), np.nan)
    v = np.asarray(Image.open(p).convert("RGB")).astype(np.int64)
    v = v[..., 0] * 65536 + v[..., 1] * 256 + v[..., 2]
    return np.where(v == 1 << 23, np.nan, np.where(v < 1 << 23, v, v - (1 << 24)) * 0.01)


def height(lon, lat, z=14):
    """Metres above sea level, from the four mesh points around each place."""
    n = 256 * 2 ** z
    px, py = (np.asarray(lon) + 180) / 360 * n - 0.5, (1 - np.arcsinh(np.tan(np.radians(lat))) / np.pi) / 2 * n - 0.5
    x, y = np.floor(px).astype(int), np.floor(py).astype(int)
    f = lambda i, j: np.array([tile(a // 256, b // 256)[b % 256, a % 256] for a, b in zip(i.ravel(), j.ravel())]).reshape(i.shape)   # noqa: E731
    u, v = px - x, py - y
    return (f(x, y) * (1 - u) + f(x + 1, y) * u) * (1 - v) + (f(x, y + 1) * (1 - u) + f(x + 1, y + 1) * u) * v


def every(x, y, step=10.0):
    """Points every `step` metres along a line: lon, lat, metres from its start."""
    s = np.concatenate([[0], np.cumsum(metres(x[:-1], y[:-1], x[1:], y[1:]))])
    t = np.append(np.arange(0, s[-1], step), s[-1])
    return np.interp(t, s, x), np.interp(t, s, y), t


def climb(h, least):
    """Metres climbed along the heights h, when a rise or a fall smaller than `least` is not counted."""
    up, low, high, rising = 0.0, h[0], h[0], False
    for v in h[1:]:
        if rising:
            if v > high:
                high = v
            elif high - v >= max(least, 1e-9):
                up, low, rising = up + high - low, v, False
        else:
            if v < low:
                low = v
            elif v - low >= max(least, 1e-9):
                high, rising = v, True
    return up + (high - low if rising else 0.0)


# ---------- roads ----------
def piece(r):
    """The ways that start inside BOX."""
    s, n = r["start"], r["node"]
    f = n[s[:-1]]
    ok = (r["lon"][f] > BOX[0]) & (r["lon"][f] < BOX[2]) & (r["lat"][f] > BOX[1]) & (r["lat"][f] < BOX[3])
    size = np.diff(s)
    return {**r, "way": r["way"][ok], "start": np.concatenate([[0], np.cumsum(size[ok])]), "node": n[np.repeat(ok, size)]}


def thin(x, y, tol):
    """Fewer points for a drawing: every point moves less than tol metres (Douglas-Peucker)."""
    p = np.column_stack([x * np.cos(np.radians(y.mean())), y]) * 111_000
    keep, todo = np.zeros(len(x), bool), [(0, len(x) - 1)]
    keep[[0, -1]] = True
    while todo:
        a, b = todo.pop()
        if b - a < 2:
            continue
        d, q = p[b] - p[a], p[a + 1:b] - p[a]
        n = np.hypot(*d)
        e = np.abs(q[:, 0] * d[1] - q[:, 1] * d[0]) / n if n > 0 else np.hypot(q[:, 0], q[:, 1])
        m = int(e.argmax())
        if e[m] > tol:
            keep[a + 1 + m] = True
            todo += [(a, a + 1 + m), (a + 1 + m, b)]
    return keep


def line(x, y, tol=8.0):
    k = thin(x, y, tol)
    return np.round(np.column_stack([x[k], y[k]]), 6).tolist()


def stretches(keys, d):
    """A route as [key, km] in order; a stretch shorter than 300 m is joined to the one before."""
    out = []
    for k, m in zip(keys, d):
        if out and out[-1][0] == k:
            out[-1][1] += m
        else:
            out.append([k, m])
    big = []
    for k, m in out:
        if big and (m < 300 or big[-1][0] == k):
            big[-1][1] += m
        else:
            big.append([k, m])
    return [[*k, round(m / 1000, 2)] for k, m in big]


def road(net, r, p, q):
    """The shorter of the way there and the way back: km, its line, its roads."""
    (i, k), off = net.snap(np.array([p[0], q[0]]), np.array([p[1], q[1]]))
    x, y, way, m = min((net.route(int(a), int(b)) for a, b in ((i, k), (k, i))), key=lambda v: v[3])
    if x[0] != net.lon[i]:
        x, y, way = x[::-1], y[::-1], way[::-1]
    w, t = r["way"][way], r["text"]
    return dict(km=round(m / 1000, 3), moved=[round(float(v)) for v in off], line=line(x, y),
                roads=stretches([(t[v[10]], t[v[11]], CLASSES[v[1]]) for v in w], metres(x[:-1], y[:-1], x[1:], y[1:]))), (x, y)


def sides(r, land, towns, ends):
    """The car roads and tracks of each town that can be reached from its place without leaving the town, within SIDE metres; and the two nearest points of the two sides."""
    from scipy.sparse import csr_matrix
    from scipy.sparse.csgraph import dijkstra
    from scipy.spatial import cKDTree
    net = Network({**r, "gate": r["gate"][:0]}, track="all", private=True, oneway=False)
    at = land(net.lon, net.lat)
    far = {}
    for s in "ab":
        ok = at == towns[s]
        e = ok[net.src] & ok[net.to]
        g = csr_matrix((net.km[e], (net.src[e], net.to[e])), shape=(net.n, net.n))
        i = int(metres(net.lon, net.lat, *ends[s]).argmin())
        far[s] = dijkstra(g, directed=False, indices=i, limit=SIDE)
    k = {s: np.flatnonzero(np.isfinite(far[s])) for s in "ab"}
    f = lambda v: np.column_stack([net.lon[v] * 111320 * math.cos(math.radians(35.88)), net.lat[v] * 110950])   # noqa: E731
    d, j = cKDTree(f(k["b"])).query(f(k["a"]))
    i = int(d.argmin())
    a, b = k["a"][i], k["b"][j[i]]
    x, y, way, m = net.route(int(metres(net.lon, net.lat, *ends["a"]).argmin()), int(a))
    x2, y2, way2, m2 = net.route(int(metres(net.lon, net.lat, *ends["b"]).argmin()), int(b))
    t = r["text"]
    tell = lambda w: dict(way=int(w[0]), name=t[w[10]], kind=CLASSES[w[1]], car_tag=["nothing written", "yes", "no"][w[2]])   # noqa: E731
    out = dict(gap_km=round(float(metres(net.lon[a], net.lat[a], net.lon[b], net.lat[b])) / 1000, 3))
    for s, v, xx, yy, ww, mm in (("a", a, x, y, way, m), ("b", b, x2, y2, way2, m2)):
        out[s] = dict(at=[round(float(net.lon[v]), 6), round(float(net.lat[v]), 6)], height=round(float(height(net.lon[v:v + 1], net.lat[v:v + 1])[0])), road_km=round(float(far[s][v]) / 1000, 2), last=tell(r["way"][ww[-1]]),
                      roads=stretches([(t[w[10]], t[w[11]], CLASSES[w[1]]) for w in r["way"][ww]], metres(xx[:-1], yy[:-1], xx[1:], yy[1:])), line=line(xx, yy), reached=int(len(k[s])))
    px, py, _ = every(*(np.array([out[s]["at"][v] for s in "ab"]) for v in (0, 1)))
    out["ridge_between"] = round(float(height(px, py).max()))
    return out


def later(r, ends, say, inside):
    """Added after the first results (tables.md says so). cut: what is left when one bridge of a place's only road is taken away.
    stopped: the two nearest points of 東京都's 林道日向沢線 (奥多摩町; its work was stopped) and 埼玉県's road of the same name (飯能市), which joins 林道広河原逆川線."""
    from scipy.spatial import cKDTree
    out = {"cut": {}}
    for label, ways in {"平石橋 (日原街道)": [146030051], "浦山大橋 (県道73号)": [138337120]}.items():
        ok = ~np.isin(r["way"][:, 0], ways)
        assert (~ok).sum() == len(ways), label
        size = np.diff(r["start"])
        q = {**r, "way": r["way"][ok], "start": np.concatenate([[0], np.cumsum(size[ok])]), "node": r["node"][np.repeat(ok, size)]}
        for name, rules, gate in (("basic", {}, r["gate"]), ("all tracks, every gate and closure open", dict(track="all", private=True), r["gate"][:0])):
            n = Network({**q, "gate": gate}, **rules)
            i, k = (int(metres(n.lon, n.lat, *ends[s]).argmin()) for s in "ab")
            m = min(n.route(i, k)[3], n.route(k, i)[3])
            out["cut"][f"{label}: {name}"] = round(m / 1000, 1) if np.isfinite(m) else None
    t, s, n = r["text"], r["start"], r["node"]
    w = [i for i in range(len(r["way"])) if t[r["way"][i, 10]] == "林道日向沢線" and 139.05 < r["lon"][n[s[i]]] < 139.2 and 35.8 < r["lat"][n[s[i]]] < 35.95]
    v = np.concatenate([n[s[i]:s[i + 1]] for i in w])
    v = np.column_stack([r["lon"][v], r["lat"][v]])
    k = inside(*v.T)
    a, b = v[k], v[~k]
    f = lambda v: np.column_stack([v[:, 0] * 111320 * math.cos(math.radians(35.88)), v[:, 1] * 110950])   # noqa: E731
    d, j = cKDTree(f(b)).query(f(a))
    i = int(d.argmin())
    px, py, _ = every(np.array([a[i, 0], b[j[i], 0]]), np.array([a[i, 1], b[j[i], 1]]))
    h = height(px, py)
    out["stopped"] = dict(gap_km=round(float(metres(*a[i], *b[j[i]])) / 1000, 2), tokyo=dict(at=a[i].tolist(), height=round(float(h[0]))), saitama=dict(at=b[j[i]].tolist(), height=round(float(h[-1]))), highest_between=round(float(h.max())),
                          lines={side: [np.round(np.column_stack([r["lon"][n[s[q]:s[q + 1]]], r["lat"][n[s[q]:s[q + 1]]]]), 6).tolist() for q in w if bool(inside(r["lon"][n[s[q]:s[q + 1]]], r["lat"][n[s[q]:s[q + 1]]]).mean() > 0.5) == (side == "tokyo")] for side in ("tokyo", "saitama")})
    return out


# ---------- on foot ----------
def footways():
    """Every way a person may walk inside a small box around the two places (OpenStreetMap), and the stations of the comparison."""
    out = read.CACHE / "ridge-foot.json"
    if not out.exists():
        import osmium
        ways, stations = [], {}
        for o in osmium.FileProcessor(str(read.get(read.PBF, read.CACHE / "osm/japan.osm.pbf"))).with_locations().with_filter(osmium.filter.KeyFilter("highway", "railway")):
            t = o.tags
            if o.is_node():
                if t.get("railway") == "station" and t.get("name", "").removesuffix("駅") in STATIONS and 139 < o.lon < 140.6 and 35 < o.lat < 36.5:
                    stations.setdefault(t["name"].removesuffix("駅"), []).append([o.lon, o.lat, t.get("operator", "")])
            elif o.is_way() and "highway" in t and t.get("area") != "yes":
                n = [(q.ref, q.lon, q.lat) for q in o.nodes if q.location.valid()]
                if len(n) > 1 and 138.9 < n[0][1] < 139.25 and 35.75 < n[0][2] < 36.0:
                    ways.append([o.id, t["highway"], t.get("foot") or t.get("access") or "", t.get("name", ""), t.get("foot", ""), t.get("access", ""), t.get("sac_scale", ""), t.get("trail_visibility", ""), n])
        out.write_text(json.dumps(dict(ways=ways, stations=stations), ensure_ascii=False))
    return json.loads(out.read_text())


class Walk:
    def __init__(self, ways, shut=()):
        ok = {"trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "living_street", "road", "service", "trunk_link", "primary_link", "secondary_link", "tertiary_link"} | FOOT
        self.ways = [w for w in ways if w[1] in ok and w[2] not in FOOTNO and w[0] not in shut]
        ids, p, e, way = {}, [], [], []
        for q, w in enumerate(self.ways):
            last = None
            for ref, x, y in w[8]:
                i = ids.setdefault(ref, len(ids))
                if i == len(p):
                    p.append((x, y))
                if last is not None and last != i:
                    e.append((last, i))
                    way.append(q)
                last = i
        self.lon, self.lat = np.array(p).T
        self.a, self.b = np.array(e).T
        self.way = np.array(way)
        self.d = metres(self.lon[self.a], self.lat[self.a], self.lon[self.b], self.lat[self.b])

    def route(self, p, q):
        from scipy.sparse import csr_matrix
        from scipy.sparse.csgraph import dijkstra
        n = len(self.lon)
        a, b, d = np.concatenate([self.a, self.b]), np.concatenate([self.b, self.a]), np.tile(self.d, 2)
        o = np.lexsort((d, b, a))
        a, b, d, w = a[o], b[o], d[o], np.tile(self.way, 2)[o]
        one = np.r_[True, (a[1:] != a[:-1]) | (b[1:] != b[:-1])]
        a, b, d, w = a[one], b[one], d[one], w[one]
        i, k = (int(metres(self.lon, self.lat, *v).argmin()) for v in (p, q))
        off = [round(float(metres(self.lon[v], self.lat[v], *u)), 1) for v, u in ((i, p), (k, q))]
        dist, prev = dijkstra(csr_matrix((d, (a, b)), shape=(n, n)), indices=i, return_predecessors=True)
        if not np.isfinite(dist[k]):
            return None
        v = [k]
        while v[-1] != i:
            v.append(int(prev[v[-1]]))
        v = np.array(v[::-1])
        key = a * n + b
        e = np.searchsorted(key, v[:-1].astype(np.int64) * n + v[1:])
        x, y = self.lon[v], self.lat[v]
        px, py, s = every(x, y)
        h = height(px, py)
        ws = [self.ways[c] for c in w[e]]
        top = int(h.argmax())
        return dict(km=round(float(dist[k]) / 1000, 3), moved=off, up={str(t): round(climb(h, t)) for t in (5, 0, 10)}, down={str(t): round(climb(h[::-1], t)) for t in (5, 0, 10)},
                    top=dict(at=[round(float(px[top]), 6), round(float(py[top]), 6)], height=round(float(h[top])), km=round(float(s[top]) / 1000, 2)),
                    parts=stretches([(c[3], c[1], c[6]) for c in ws], d[e]), ways=list(dict.fromkeys(c[0] for c in ws)), line=line(x, y), heights=[[round(float(u) / 1000, 3), round(float(z), 1)] for u, z in zip(s[::5], h[::5])])


# ---------- the same yardstick nearby ----------
def around(net, c, r, m, land, middle):
    """Every pair of inhabited cells within 10 km of each other whose two ends lie within a radius of the middle: all of them measured again here."""
    from scipy.spatial import cKDTree
    k = np.flatnonzero((c["people"] >= 10) & (metres(c["full_lon"], c["full_lat"], *middle) < 42_000))
    at, _ = net.snap(c["full_lon"][k], c["full_lat"][k])
    k, at = k[at >= 0], at[at >= 0]
    x, y = net.lon[at], net.lat[at]
    p = np.array(sorted(cKDTree(np.column_stack([x * 90000, y * 110950])).query_pairs(10_300)))
    air = metres(x[p[:, 0]], y[p[:, 0]], x[p[:, 1]], y[p[:, 1]])
    p, air = p[(air <= 10_000) & (air > 0)], air[(air <= 10_000) & (air > 0)]
    d = np.concatenate([p, p[:, ::-1]])
    o = np.lexsort((d[:, 1], d[:, 0]))
    first = np.concatenate([[0], np.cumsum(np.bincount(d[:, 0], minlength=len(at)))])
    got = np.empty(len(d), np.float32)
    got[o] = net.far(at, first, d[o, 1])
    way = np.minimum(got[:len(p)], got[len(p):])
    off = metres(x, y, *middle)
    spot = np.array([s[2:] for s in r["spots"]])

    def name(i):
        q = metres(x[i], y[i], spot[:, 0], spot[:, 1])
        u = int(land(x[i:i + 1], y[i:i + 1])[0])
        return dict(at=[round(float(x[i]), 6), round(float(y[i]), 6)], cell=int(c["code"][k[i]]), people=int(c["people"][k[i]]), town=m["pref"][u - 1] + m["name"][u - 1] if 0 < u <= len(m["name"]) else "", near=r["spots"][int(q.argmin())][0], near_km=round(float(q.min()) / 1000, 1))
    out = {}
    for radius in (30, 20, 40):
        ok = (off[p] <= radius * 1000).all(1) & np.isfinite(way)
        w, s, pp = way[ok], air[ok], p[ok]
        o = np.lexsort((s, -w))
        keep, size = [], []
        for q in o[:60_000]:
            a, b = pp[q]
            for g, (i, j) in enumerate(keep):
                e = lambda u, v: metres(x[u], y[u], x[v], y[v]) <= SAME   # noqa: E731
                if e(a, i) and e(b, j) or e(a, j) and e(b, i):
                    size[g] += 1
                    break
            else:
                if len(keep) == 10:
                    break
                keep.append((int(a), int(b)))
                size.append(1)
        at_km = {(int(a), int(b)): (float(u), float(v)) for (a, b), u, v in zip(pp, s, w)}
        like = (s > 8_100) & (s < 9_100)                  # neighbours about as far apart as these two
        out[str(radius)] = dict(pairs=int(ok.sum()), usual_road_at_this_distance=round(float(np.median(w[like])) / 1000, 1), usual_of=int(like.sum()), no_road=int(((off[p] <= radius * 1000).all(1) & ~np.isfinite(way)).sum()), middle_ratio=round(float(np.median(w / s)), 3),
                                far={str(t): int((w >= t * 1000).sum()) for t in (30, 40, 50, 60)},
                                top=[dict(a=name(a), b=name(b), air=round(at_km[a, b][0] / 1000, 2), road=round(at_km[a, b][1] / 1000, 1), ratio=round(at_km[a, b][1] / at_km[a, b][0], 1), pairs=n) for (a, b), n in zip(keep, size)])
    return out, (c["code"][k], p, air, way)


def against(found):
    """The same pairs in the earlier nationwide result, when its file is there: the largest difference in metres."""
    f = read.CACHE / "pairs.npz"
    if not f.exists():
        return None
    code, p, air, way = found
    z, c = np.load(f), read.cells()
    inv = np.full(len(c["code"]), -1)
    inv[np.searchsorted(c["code"], code)] = np.arange(len(code))
    i, j = inv[z["i"]], inv[z["j"]]
    ok = (i >= 0) & (j >= 0) & (z["air"] <= 10_000)
    n = len(code)
    key = lambda a, b: np.minimum(a, b) * n + np.maximum(a, b)   # noqa: E731
    k0, v0 = key(i[ok].astype(np.int64), j[ok]), z["road"][ok]
    k1 = key(p[:, 0].astype(np.int64), p[:, 1])
    o0, o1 = np.argsort(k0), np.argsort(k1)
    both = np.intersect1d(k0, k1)
    a, b = v0[o0][np.searchsorted(k0[o0], both)], way[o1][np.searchsorted(k1[o1], both)]
    fin = np.isfinite(a) & np.isfinite(b)
    d = np.abs(a[fin] - b[fin])
    return dict(pairs_here=int(len(k1)), pairs_earlier=int(len(k0)), in_both=int(len(both)), largest_difference_m=round(float(d.max()), 1), differ_more_than_50_m=int((d > 50).sum()), one_has_no_road=int((np.isfinite(a) != np.isfinite(b)).sum()))


def main():
    t0 = time.time()
    say = lambda *a: print(f"[{time.time() - t0:4.0f} s]", *a, flush=True)   # noqa: E731
    r, c, m = read.roads(), read.cells(), read.municipalities()
    r = piece(r)
    say("roads of", r["stamp"], f"{len(r['way']):,} ways in the box")
    sheet = m["land"]

    def land(lon, lat):
        """Number of the municipality + 1 at each place."""
        lon, lat = np.asarray(lon), np.asarray(lat) * 1.5
        out = np.zeros(lon.shape, int)
        sx, sy = lon.astype(int), lat.astype(int)
        for u, v in {(int(a), int(b)) for a, b in zip(sx, sy)}:
            if f"{u}_{v}" in sheet:
                q, px = (sx == u) & (sy == v), sheet[f"{u}_{v}"]
                out[q] = px[((lat[q] % 1) * px.shape[0]).astype(int), ((lon[q] % 1) * px.shape[1]).astype(int)]
        return out

    out = {"stamp": r["stamp"], "box": BOX}
    net = Network(r)
    q = {s: int(np.searchsorted(c["code"], CELLS[s])) for s in "ab"}
    (i, k), off = net.snap(c["full_lon"][list(q.values())], c["full_lat"][list(q.values())])
    ends = {"a": (float(net.lon[i]), float(net.lat[i])), "b": (float(net.lon[k]), float(net.lat[k]))}
    for s in "ab":
        out[s] = dict(cell=CELLS[s], people=int(c["people"][q[s]]), at=[round(v, 6) for v in ends[s]], middle_of_250m=[round(float(c["full_lon"][q[s]]), 6), round(float(c["full_lat"][q[s]]), 6)], height=round(float(height(*(np.array([v]) for v in ends[s]))[0]), 1))
    air = float(metres(*ends["a"], *ends["b"]))
    out["air_km"] = round(air / 1000, 3)
    runs = {"basic": ({}, r), "all tracks": (dict(track="all"), r), "tracks and closed roads": (dict(track="all", private=True), r), "everything open, barriers too": (dict(track="all", private=True), {**r, "gate": r["gate"][:0]}), "closed roads, no tracks, barriers too": (dict(private=True), {**r, "gate": r["gate"][:0]})}
    out["road"] = {}
    for name, (rules, data) in runs.items():
        n = net if name == "basic" else Network(data, **rules)
        out["road"][name], _ = road(n, r, ends["a"], ends["b"])
        say(name, out["road"][name]["km"], "km")
    assert abs(out["air_km"] - EARLIER["air"]) < 0.02 and abs(out["road"]["basic"]["km"] - EARLIER["road"]) < 0.06, (out["air_km"], out["road"]["basic"]["km"])
    out["ratio"] = round(out["road"]["basic"]["km"] * 1000 / air, 2)

    x, y, s = every(np.array([ends["a"][0], ends["b"][0]]), np.array([ends["a"][1], ends["b"][1]]))
    h = height(x, y)
    t = int(h.argmax())
    out["profile"] = dict(points=len(h), top=dict(at=[round(float(x[t]), 6), round(float(y[t]), 6)], height=round(float(h[t]), 1), km_from_a=round(float(s[t]) / 1000, 2)), above_a=round(float(h[t] - h[0]), 1), above_b=round(float(h[t] - h[-1]), 1),
                          border_km=[round(float(s[q]) / 1000, 2) for q in np.flatnonzero(np.diff(land(x, y)))],
                          heights=[[round(float(u) / 1000, 3), round(float(v), 1)] for u, v in zip(s[::5], h[::5])], climb_along={str(v): round(climb(h, v)) for v in (5, 0, 10)})
    say("profile", out["profile"]["top"])

    number = {v: [i + 1 for i, (n, p) in enumerate(zip(m["name"], m["pref"])) if n == v and p in ("東京都", "埼玉県")] for v in TOWNS.values()}
    out["track_ends"] = sides(r, land, {s: number[TOWNS[s]][0] for s in "ab"}, ends)
    say("track ends", out["track_ends"]["gap_km"], "km apart")

    f = footways()
    out["foot"] = Walk(f["ways"]).route(ends["a"], ends["b"])
    say("on foot", out["foot"]["km"], "km, up", out["foot"]["up"])

    middle = ((ends["a"][0] + ends["b"][0]) / 2, (ends["a"][1] + ends["b"][1]) / 2)
    out["around"], found = around(net, c, r, m, land, middle)
    out["against_earlier"] = against(found)
    for q in out["around"]["30"]["top"][:3]:              # their roads, for the map
        q["line"] = road(net, r, q["a"]["at"], q["b"]["at"])[0]["line"]
    say("nearby", {k: (v["pairs"], v["far"]) for k, v in out["around"].items()}, out["against_earlier"])

    out["from_tokyo"] = {}
    for n, v in f["stations"].items():
        out["from_tokyo"][n], _ = road(net, r, TOKYO, v[0][:2])
        out["from_tokyo"][n]["operators"] = [w[2] for w in v]
    say("from 東京駅", {n: v["km"] for n, v in out["from_tokyo"].items()})
    out["later"] = later(r, ends, say, lambda x, y: land(x, y) == number["奥多摩町"][0])
    say("later", out["later"])
    (HERE / "result.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    tables(out)


def tables(o):
    """result.json as tables for a reader -> ../tables.md"""
    L = ["# 測った表(`ridge/measure.py` が書いた。手で直さない)", "", f"OpenStreetMap のデータの時刻: {o['stamp']}。© OpenStreetMap contributors(ODbL 1.0)。高さ: 国土地理院 標高タイル(10 m メッシュ)を加工。", ""]
    L += ["## 2つの場所", "", "| | 1 km のマス | 人(2020年) | 点 | 高さ m |", "|---|---|---|---|---|"]
    L += [f"| {n} | {o[s]['cell']} | {o[s]['people']} | {o[s]['at'][1]}, {o[s]['at'][0]} | {o[s]['height']} |" for s, n in (("a", "日原(東京都奥多摩町)"), ("b", "川俣(埼玉県秩父市)"))]
    L += ["", "## 直線と道", "", f"直線 {o['air_km']} km。道 {o['road']['basic']['km']} km。{o['ratio']}倍。", "", "| 決まり | 道 km |", "|---|---|"] + [f"| {k} | {v['km']} |" for k, v in o["road"].items()]
    L += ["", "基本の道すじ:", "", "| 道 | 番号 | km |", "|---|---|---|"] + [f"| {a or '(名前なし)'} | {b} | {k} |" for a, b, _, k in o["road"]["basic"]["roads"]]
    p = o["profile"]
    L += ["", "## 直線の下の高さ", "", f"いちばん高い所 {p['top']['height']} m(日原から {p['top']['km_from_a']} km)。日原より {p['above_a']} m、川俣より {p['above_b']} m 高い。市町の境をこえる所: 日原から {p['border_km']} km。"]
    t = o["track_ends"]
    L += ["", "## 両側の林道が、いちばん近づく所", "", f"いちばん近い2点は、直線で {t['gap_km']} km。間のいちばん高い所 {t['ridge_between']} m。", "", "| 側 | 線 | 点 | 高さ m | 場所からの道 km |", "|---|---|---|---|---|"]
    L += [f"| {TOWNS[s]} | {t[s]['last']['name']} | {t[s]['at'][1]}, {t[s]['at'][0]} | {t[s]['height']} | {t[s]['road_km']} |" for s in "ab"]
    f = o["foot"]
    L += ["", "## 歩く道", "", f"データの中のいちばん短い道 {f['km']} km。いちばん高い所 {f['top']['height']} m(日原から {f['top']['km']} km)。", "", "| 数えない上がり下がり | 登り m(日原から川俣) | 登り m(川俣から日原) |", "|---|---|---|"]
    L += [f"| {k} m 未満 | {f['up'][k]} | {f['down'][k]} |" for k in ("5", "0", "10")]
    for k, v in o["around"].items():
        L += ["", f"## まわり {k} km", "", f"組 {v['pairs']:,}。倍率の真ん中の値 {v['middle_ratio']}。直線 8.1〜9.1 km の組({v['usual_of']:,})の道の真ん中の値 {v['usual_road_at_this_distance']} km。道が 30 km 以上 {v['far']['30']}、40 km 以上 {v['far']['40']}、50 km 以上 {v['far']['50']}、60 km 以上 {v['far']['60']} 組。", "", "| 順位 | 端1 | 端2 | 直線 km | 道 km | 倍率 | まとめた組 |", "|---|---|---|---|---|---|---|"]
        L += [f"| {n} | {q['a']['town']}({q['a']['near']}) | {q['b']['town']}({q['b']['near']}) | {q['air']:.2f} | {q['road']} | {q['ratio']} | {q['pairs']} |" for n, q in enumerate(v["top"], 1)]
    L += ["", "## 東京駅から", "", "| 駅 | 道 km |", "|---|---|"] + [f"| {k} | {v['km']} |" for k, v in sorted(o["from_tokyo"].items(), key=lambda v: v[1]["km"])]
    L += ["", "## 2本目の全国の計算とのくらべ", "", f"{o['against_earlier']}", "", "## 結果を見たあとに足した計算", "", "| 何 | km |", "|---|---|"] + [f"| {k.replace(": ", " を切る: ")} | {'つながらない' if v is None else v} |" for k, v in o["later"]["cut"].items()]
    q = o["later"]["stopped"]
    L += ["", f"東京都の林道日向沢線と、埼玉県の林道日向沢線(林道広河原逆川線につながる)の、いちばん近い2点: 直線で {q['gap_km']} km(東京側 {q['tokyo']['height']} m、埼玉側 {q['saitama']['height']} m、間のいちばん高い所 {q['highest_between']} m)。"]
    (HERE.parent / "tables.md").write_text("\n".join(L) + "\n")


def check():
    assert climb(np.array([0, 10, 8, 20, 3, 5, 4]), 5) == 20 and climb(np.array([0, 10, 8, 20, 3, 5, 4]), 0) == 24
    x, y, s = every(np.array([139.0, 139.0]), np.array([35.0, 35.01]))
    assert abs(s[-1] - 1109.5) < 1 and abs(np.diff(s)[0] - 10) < 1e-9
    assert 3765 < float(height(np.array([138.7274]), np.array([35.3606]))[0]) < 3779        # 富士山 剣ヶ峰 3,776 m
    w = Walk([[1, "path", "", "", "", "", "", "", [[1, 139.0, 35.0], [2, 139.0, 35.01]]], [2, "path", "no", "", "no", "", "", "", [[1, 139.0, 35.0], [3, 139.001, 35.0], [2, 139.0, 35.01]]], [3, "track", "", "", "", "", "", "", [[2, 139.0, 35.01], [3, 139.001, 35.0]]]])
    assert len(w.d) == 2 and {v[0] for v in w.ways} == {1, 3}
    print("measure.py ok")


if __name__ == "__main__":
    check()
    if sys.argv[1:] != ["check"]:
        main()
