# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy", "scipy", "numba", "osmium", "pillow"]
# ///
"""Close in a straight line, far by road: every pair of neighbours in Japan, measured with one yardstick (../definitions.md, fixed first).
    uv run measure.py             # raw data -> result.json (downloads about 4 GB the first time; then about 40 minutes on 30 cores)
    uv run measure.py <run> ...   # only these runs again (names: RUNS below)
A = settlements: 1 km census cells with 10 or more people, within 10 km of each other (also 5 and 20).
B = town halls of municipalities that share a border, within 20 km (also 10, 30, no limit)."""
import json
import re
import sys
import time
from pathlib import Path

import numba as nb
import numpy as np
import read
from graph import Network
from read import metres

HERE = Path(__file__).resolve().parent
SAME = 10_000.0                  # metres: two pairs whose ends lie this close to each other are one place
RUNS = {
    "base": {}, "ferry where a car is written": dict(ferry="yes"), "ferry, all not closed to cars": dict(ferry="all"),
    "paved tracks": dict(track="paved"), "all tracks": dict(track="all"), "private and closed roads": dict(private=True),
    "gates closed": dict(gates=False), "winter closures": dict(winter=True), "no 林道": dict(rindo=False), "no service roads": dict(service=False),
    "one-way ignored": dict(oneway=False), "all-year closures": dict(closed=True),
    "all-year closures and unconfirmed roads": dict(closed=True, unconfirmed=True),
}
PEOPLE = {"1 or more people": 1, "50 or more people": 50, "100 or more people": 100}


# ---------- pairs ----------
@nb.njit(cache=True)
def _m(x0, y0, x1, y1):
    m = np.radians((y0 + y1) / 2)
    w = 1 - 0.006694380022900787 * np.sin(m) ** 2
    return np.hypot(np.radians(x1 - x0) * 6378137.0 / np.sqrt(w) * np.cos(m), np.radians(y1 - y0) * 6378137.0 * (1 - 0.006694380022900787) / w ** 1.5)


@nb.njit(parallel=True, cache=True)
def _near(lon, lat, lim, first, out, d):
    """Places sorted by latitude. Two passes: count (out empty), then fill. Every pair is there twice, once from each side."""
    n, fill = len(lon), len(out) > 0
    count = np.zeros(n + 1, np.int64)
    dy = lim / 110000.0
    for i in nb.prange(n):
        k = 0
        for j in range(np.searchsorted(lat, lat[i] - dy), np.searchsorted(lat, lat[i] + dy, side="right")):
            if j != i and abs(lon[j] - lon[i]) < dy * 1.6:
                s = _m(lon[i], lat[i], lon[j], lat[j])
                if s <= lim and s > 0:
                    if fill:
                        out[first[i] + k], d[first[i] + k] = j, s
                    k += 1
        count[i + 1] = k
    return np.cumsum(count)


def near(lon, lat, lim):
    z = np.zeros(0, np.int32), np.zeros(0, np.float32)
    first = _near(lon, lat, lim, np.zeros(1, np.int64), *z)
    out, d = np.empty(first[-1], np.int32), np.empty(first[-1], np.float32)
    _near(lon, lat, lim, first, out, d)
    return first, out, d


@nb.njit(parallel=True, cache=True)
def _back(first, partner, road):
    """The shorter of the way there and the way back."""
    out = np.empty(len(road), np.float32)
    for i in nb.prange(len(first) - 1):
        for k in range(first[i], first[i + 1]):
            j = partner[k]
            a, b = first[j], first[j + 1]
            while a < b:                                          # partners are sorted
                m = (a + b) // 2
                if partner[m] < i:
                    a = m + 1
                else:
                    b = m
            out[k] = min(road[k], road[a])
    return out


class Land:
    def __init__(self, sheets):
        keys = list(sheets)
        self.sheet = np.full((40, 80), -1, np.int32)
        for i, k in enumerate(keys):
            x, y = map(int, k.split("_"))
            self.sheet[x - 120, y] = i
        self.px = np.stack([sheets[k] for k in keys])

    def at(self, lon, lat):
        """Number of the municipality + 1 at each place; 0 = sea."""
        x, y = np.asarray(lon), np.asarray(lat) * 1.5
        s = self.sheet[x.astype(int) - 120, y.astype(int)]
        return np.where(s < 0, 0, self.px[s, ((y % 1) * self.px.shape[1]).astype(int), ((x % 1) * self.px.shape[2]).astype(int)])

    def sea(self, x0, y0, x1, y1):
        """Metres of sea under each straight line."""
        return _sea(self.sheet, self.px, x0, y0, x1, y1)


@nb.njit(parallel=True, cache=True)
def _sea(sheet, px, x0, y0, x1, y1):
    out = np.zeros(len(x0), np.float32)
    for i in nb.prange(len(x0)):
        d = _m(x0[i], y0[i], x1[i], y1[i])
        n, wet = int(d / 100) + 1, 0
        for k in range(n):
            t = (k + 0.5) / n
            x, y = x0[i] + (x1[i] - x0[i]) * t, (y0[i] + (y1[i] - y0[i]) * t) * 1.5
            s = sheet[int(x) - 120, int(y)]
            wet += s < 0 or px[s, int(y % 1 * px.shape[1]), int(x % 1 * px.shape[2])] == 0
        out[i] = wet * d / n
    return out


@nb.njit(cache=True)
def _groups(i, j, x, y, most):
    """Walk down a ranking: a pair whose two ends lie within SAME of the two ends of an earlier one is the same place. Returns the first pair of each place, and how many pairs it holds."""
    keep, size = [0][:0], [0][:0]
    for k in range(len(i)):
        for g in range(len(keep)):
            a, b = i[keep[g]], j[keep[g]]
            if (_m(x[i[k]], y[i[k]], x[a], y[a]) <= SAME and _m(x[j[k]], y[j[k]], x[b], y[b]) <= SAME) or (_m(x[i[k]], y[i[k]], x[b], y[b]) <= SAME and _m(x[j[k]], y[j[k]], x[a], y[a]) <= SAME):
                size[g] += 1
                break
        else:
            if len(keep) == most:
                break
            keep.append(k)
            size.append(1)
    return keep, size


# ---------- places ----------
def halls(r, m, land, c):
    """The town hall of every municipality: OSM's, or (flag False) the middle of its fullest cell."""
    plain = lambda s: s.translate(str.maketrans("ヶヵ驒（）", "ケカ騨()")).replace("ガ", "ケ")   # noqa: E731
    sure, maybe = {}, {}
    for name, x, y in r["halls"]:
        s = re.sub(r"\s|\([ -~]*\)", "", plain(name))            # "○○市役所 (○○ City Hall)"
        s = re.sub(r"^.{1,4}郡(?=.+[町村]役場)", "", re.sub(r"^(北海道|東京都|京都府|大阪府|.{2,3}県)", "", s))
        t = re.match(r"(.+?(?:市|区|町|村))役(?:所|場)(.*)$", s) or re.match(r"(.+?市)市役所(.*)$", s)
        if t and not re.search(r"支所|出張所|分室|センター|別館|分館|分庁|診療所|体育館|会館|旧", t[2]):
            (sure if re.fullmatch(r"(\(?(本庁|本館|新庁舎|庁舎).*)?", t[2]) else maybe).setdefault(t[1], []).append((x, y, int(land.at([x], [y])[0])))
    home = land.at(c["lon"], c["lat"])
    out = []
    for i, (name, pref) in enumerate(zip(m["name"], m["pref"])):
        q = plain(name or "")
        hit = [h for h in sure.get(q, []) if h[2] == i + 1] or [h for h in maybe.get(q, []) if h[2] == i + 1] \
            or [h for h in sure.get(q, []) if 0 < h[2] <= len(m["pref"]) and m["pref"][h[2] - 1] == pref and m["name"][h[2] - 1] != name]      # an island's town hall in the city of its port
        k = np.flatnonzero(home == i + 1)
        k = k[c["people"][k].argmax()] if len(k) else None
        if hit:                                                    # several halls of one name: the one nearest to the fullest cell
            h = min(hit, key=lambda h: metres(h[0], h[1], c["full_lon"][k], c["full_lat"][k]))
            out.append((h[0], h[1], True))
        elif k is not None:
            out.append((float(c["full_lon"][k]), float(c["full_lat"][k]), False))
        else:
            out.append((np.nan, np.nan, False))                    # the 6 villages of the northern islands
    return out


def summary(kind, x, y, i, j, air, road, names, land, limits, least, most=30):
    """The rankings of one run. kind "A" joins pairs of the same place."""
    sea = land.sea(x[i], y[i], x[j], y[j])
    out = {}
    for lim in limits:
        for by, v, low in (("road", road, 0), ("ratio", road / air, least), ("extra", road - air, 0)):
            for where, ok in (("all", True), ("land", sea <= 1000)):
                k = np.flatnonzero((air <= lim * 1000) & (air >= low) & np.isfinite(road) & ok)
                top = 400_000 if kind == "A" else most
                if len(k) > top:
                    k = k[np.argpartition(-v[k], top)[:top]]
                k = k[np.lexsort((air[k], -v[k]))]
                if not len(k):
                    continue
                g, size = _groups(i[k], j[k], x, y, most) if kind == "A" else (range(min(most, len(k))), [1] * most)
                out[f"{lim} km {by} {where}"] = [dict(a=names(int(i[k[q]])), b=names(int(j[k[q]])), air=round(float(air[k[q]]) / 1000, 2), road=round(float(road[k[q]]) / 1000, 1),
                                                      ratio=round(float(road[k[q]] / air[k[q]]), 1), sea=round(float(sea[k[q]]) / 1000, 1), pairs=int(s)) for q, s in zip(g, size)]
    return out


def nation(air, road, people, i, j, lim):
    """The numbers for the whole country, every pair once."""
    ok = air <= lim * 1000
    air, road, i, j = air[ok], road[ok], i[ok], j[ok]
    on = np.isfinite(road)
    ratio = road[on] / np.maximum(air[on], 1)
    out = {"pairs": int(len(air)), "no_road": int((~on).sum()), "median_ratio": round(float(np.median(ratio)), 3), "ratio_3": int((ratio >= 3).sum()), "ratio_5": int((ratio >= 5).sum())}
    for km in (30, 50, 100):
        far = on & (road >= km * 1000)
        c = np.unique(np.concatenate([i[far], j[far]]))
        out[f"road_{km}"] = {"pairs": int(far.sum()), "cells": int(len(c)), "people": int(people[c].sum())}
    return out


def same(a, b):
    """Two entries are one place (ends within SAME, in either order)."""
    d = lambda p, q: float(metres(p["at"][0], p["at"][1], q["at"][0], q["at"][1])) <= SAME   # noqa: E731
    return d(a["a"], b["a"]) and d(a["b"], b["b"]) or d(a["a"], b["b"]) and d(a["b"], b["a"])


def main(argv):
    t0 = time.time()
    say = lambda *a: print(f"[{time.time() - t0:5.0f} s]", *a, flush=True)   # noqa: E731
    r, c, m = read.roads(), read.cells(), read.municipalities()
    land = Land(m["land"])
    say("data of", r["stamp"], f"{len(r['way']):,} ways")
    hall = halls(r, m, land, c)
    say("town halls in OSM:", sum(h[2] for h in hall), "of 1741; not found:", [m["pref"][k] + m["name"][k] for k, h in enumerate(hall) if not h[2] and h[0] == h[0]])
    edge = np.array([(m["code"].index(a), m["code"].index(b)) for a, b in m["pairs"]])
    muni = land.at(c["full_lon"], c["full_lat"])
    muni = np.where((muni > 0) & (muni <= len(m["name"])), muni, land.at(c["lon"], c["lat"]))      # a cell on the shore: the other of its two points
    path = HERE / "result.json"
    res = json.loads(path.read_text()) if path.exists() and argv else {"stamp": r["stamp"], "halls_not_in_osm": [m["pref"][k] + m["name"][k] for k, h in enumerate(hall) if not h[2] and h[0] == h[0]], "runs": {}}
    spot = np.array([s[2:] for s in r["spots"]])

    def settle(net, lon, lat, label, lims, want=None):
        """Snap places, measure them: i, j (every pair once), straight metres, road metres, and the snapped places."""
        at, off = net.snap(lon, lat)
        x, y = np.where(at < 0, np.nan, net.lon[at]), np.where(at < 0, np.nan, net.lat[at])
        if want is None:
            o = np.flatnonzero(at >= 0)
            o = o[np.argsort(y[o], kind="stable")]
            first, part, air = near(x[o], y[o], lims * 1000.0)
            road = _back(first, part, net.far(at[o], first, part))
            row = np.repeat(np.arange(len(o), dtype=np.int32), np.diff(first))
            one = row < part
            i, j, air, road = o[row[one]], o[part[one]], air[one], road[one]
        else:
            w = want[(at[want] >= 0).all(1)]
            air = metres(x[w[:, 0]], y[w[:, 0]], x[w[:, 1]], y[w[:, 1]])
            d = np.concatenate([w, w[:, ::-1]])
            o = np.lexsort((d[:, 1], d[:, 0]))
            first = np.concatenate([[0], np.cumsum(np.bincount(d[:, 0], minlength=len(at)))])
            road = np.empty(len(d), np.float32)
            road[o] = net.far(at, first, d[o, 1])
            i, j, road = w[:, 0], w[:, 1], np.minimum(road[:len(w)], road[len(w):])
        say(f"  {label}: {len(lon):,} places, {int((at < 0).sum()):,} without a road within 1.5 km; {len(i):,} pairs; network {net.size[0]:,} points, {net.size[1]:,} edges")
        return i, j, air, road, x, y, at

    def cell_name(x, y):
        def f(q):
            d = metres(x[q], y[q], spot[:, 0], spot[:, 1])
            n = int(d.argmin())
            u = int(muni[q])
            return dict(at=[round(float(x[q]), 6), round(float(y[q]), 6)], cell=int(c["code"][q]), people=int(c["people"][q]), town=m["pref"][u - 1] + m["name"][u - 1] if 0 < u <= len(m["name"]) else "", near=r["spots"][n][0], near_km=round(float(d[n]) / 1000, 1))
        return f

    def view_a(net, label, lim, least=10, lon=c["full_lon"], lat=c["full_lat"], limits=None, keep=False):
        k = np.flatnonzero(c["people"] >= least)
        i, j, air, road, x, y, at = settle(net, lon[k], lat[k], label, lim)
        X, Y = np.full(len(c["code"]), np.nan), np.full(len(c["code"]), np.nan)
        X[k], Y[k] = x, y
        f = cell_name(X, Y)
        out = summary("A", X, Y, k[i], k[j], air, road, f, land, limits or [lim], 2000)
        if keep:
            np.savez(read.CACHE / "pairs.npz", i=k[i], j=k[j], air=air, road=road, lon=X, lat=Y)
            out["nation"] = {f"{q} km": nation(air, road, c["people"], k[i], k[j], q) for q in (5, 10, 20)}
            out["cells"] = {"used": int(len(k)), "no_road_near": int((at < 0).sum())}
            p = net.piece[at[at >= 0]]
            u, n = np.unique(p, return_counts=True)
            out["pieces"] = sorted(([int(n[q]), round(float(net.piece_m[u[q]]) / 1000, 1), *cell_names(net, u[q], X, Y, k, at, f)] for q in range(len(u))), key=lambda v: -v[0])
        return out

    def cell_names(net, piece, X, Y, k, at, f):
        q = k[np.flatnonzero((at >= 0) & (net.piece[np.maximum(at, 0)] == piece))]
        q = q[c["people"][q].argmax()]
        return [f(int(q))["town"], f(int(q))["near"], int(c["people"][q])]

    hx, hy = np.array([h[0] for h in hall]), np.array([h[1] for h in hall])
    big = []
    for q in range(len(m["code"])):
        k = np.flatnonzero(muni == q + 1)
        big.append(k[c["people"][k].argmax()] if len(k) else -1)
    bx, by = np.where(np.array(big) < 0, np.nan, c["full_lon"][big]), np.where(np.array(big) < 0, np.nan, c["full_lat"][big])
    known = np.flatnonzero(~np.isnan(hx))

    def view_b(net, label, lon=hx, lat=hy, want=edge, limits=(10, 20, 30, 1000)):
        lon, lat = np.where(np.isnan(lon), 148.0, lon), np.where(np.isnan(lat), 30.0, lat)     # the open sea: no road near
        i, j, air, road, x, y, at = settle(net, lon, lat, label, None, want)
        f = lambda q: dict(at=[round(float(x[q]), 6), round(float(y[q]), 6)], town=m["pref"][q] + m["name"][q], hall=bool(hall[q][2]))   # noqa: E731
        return summary("B", x, y, i, j, air, road, f, land, limits, 3000)

    everyone = [(a, b) for n, a in enumerate(known) for b in known[n + 1:] if abs(hy[a] - hy[b]) < 0.2 and abs(hx[a] - hx[b]) < 0.3]
    for name, rules in RUNS.items():
        if argv and name not in argv:
            continue
        net = Network(r, **rules)
        say(name, f"{net.n:,} points, {net.metres_of_road / 1000:,.0f} km of road")
        if name == "base":
            res["road_km"] = round(net.metres_of_road / 1000)
            res["runs"]["base"] = {"A": view_a(net, "A, 20 km", 20, limits=[5, 10, 20], keep=True), "B": view_b(net, "B")}
            for label, least in PEOPLE.items():
                res["runs"][label] = {"A": view_a(net, label, 10, least)}
            res["runs"]["middle of the cell"] = {"A": view_a(net, "middle of the cell", 10, lon=c["lon"], lat=c["lat"])}
            res["runs"]["halls, borders ignored"] = {"B": view_b(net, "halls, borders ignored", want=np.array(everyone), limits=(20,))}
            fix = json.loads((HERE / "halls-fixed.json").read_text())["halls"]
            gx, gy = (np.array([fix.get(m["pref"][q] + (m["name"][q] or ""), (hx[q], hy[q]))[v] for q in range(len(hx))]) for v in (0, 1))
            res["runs"]["halls corrected"] = {"B": view_b(net, "halls corrected", gx, gy)}
            res["runs"]["fullest cell instead of the hall"] = {"B": view_b(net, "fullest cell instead of the hall", bx, by)}
        else:
            res["runs"][name] = {"A": view_a(net, name + " A", 10), "B": view_b(net, name + " B")}
        path.write_text(json.dumps(res, ensure_ascii=False, indent=1))
        del net
    say("done")


def check():
    """The straight line, the pairs, the joining of pairs, the land."""
    assert abs(_m(139.0, 35.0, 139.0, 36.0) - 110_953) < 30 and abs(_m(139.0, 35.0, 140.0, 35.0) - 91_288) < 5      # GRS80 tables: 1 degree at 35 N
    rng = np.random.default_rng(1)
    y = np.sort(35 + rng.random(400) * 0.4)
    x = 139 + rng.random(400) * 0.4
    first, out, d = near(x, y, 9000.0)
    full = metres(x[:, None], y[:, None], x[None], y[None])
    assert first[-1] == (full <= 9000).sum() - 400 and abs(d.max() - full[full <= 9000].max()) < 0.01
    assert all((np.diff(out[a:b]) > 0).all() for a, b in zip(first, first[1:]))
    road = rng.random(len(out)).astype(np.float32)
    back = _back(first, out, road)
    k = 777
    i = np.searchsorted(first, k, side="right") - 1
    z = first[out[k]] + np.flatnonzero(out[first[out[k]]:first[out[k] + 1]] == i)[0]
    assert back[k] == back[z] == min(road[k], road[z])
    g, s = _groups(np.array([0, 2, 4]), np.array([1, 3, 5]), np.array([139, 139.5, 139.51, 139.01, 141, 142.0]), np.array([35, 35, 35, 35, 35, 35.0]), 9)
    assert list(g) == [0, 2] and list(s) == [2, 1]
    print("measure.py ok")


if __name__ == "__main__":
    check() if sys.argv[1:] == ["check"] else main(sys.argv[1:])
