# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy", "scipy", "numba", "osmium", "pillow"]
# ///
"""The road itself for the top pairs of result.json: where it runs, on which roads, and what the same trip would be if more roads were open.
    uv run routes.py              # -> routes.json (about half an hour: every route is found on the whole network)
    uv run routes.py named        # -> named.json: ports, 知床, and comparisons from 東京駅 (NAMED)
    uv run routes.py closed       # -> routes-closed.json: table B's top 10 by ratio without graph.CLOSED and graph.UNCONFIRMED (after measure.py "all-year closures and unconfirmed roads")
For each pair: the route under the basic rules, and its length when tracks, closed and private roads, or everything (foot paths excepted) may be used, and
with car ferries. A pair whose length falls when one closed road opens is a pair whose short way exists and is shut."""
import json
import sys
import time
from pathlib import Path

import numpy as np
import read
from graph import Network
from read import CLASSES, metres

HERE = Path(__file__).resolve().parent
TOP = 20
LISTS = [("A", f"{k} km road {w}") for k in (10, 5, 20) for w in ("all", "land")] + [("A", "10 km ratio all"), ("A", "10 km ratio land"), ("B", "20 km road all"), ("B", "1000 km ratio all"), ("B", "1000 km extra all")]
OPEN = {"basic": {}, "tracks": dict(track="all"), "closed roads": dict(private=True), "tracks and closed roads": dict(track="all", private=True), "ferries": dict(ferry="yes")}


# Pairs that are not in the ranking but in the video: ports, the two road ends at 知床, and what a distance from 東京駅 would be.
TOKYO = [139.7671, 35.6812]
NAMED = {
    "鬼池港-口之津港": ([130.1872, 32.5465], [130.1863, 32.6087]), "牛深港-蔵之元港": ([130.0279, 32.1944], [130.1035, 32.1886]), "三崎港-佐賀関港": ([132.1172, 33.3902], [131.8653, 33.2499]),
    "鬼池-口之津": ([130.176842, 32.54929], [130.176503, 32.594803]), "波方町宮崎-関前岡村": ([132.907508, 34.113707], [132.886134, 34.18448]), "牛深町-蔵之元(100人以上)": ([130.032924, 32.182001], [130.107785, 32.184624]),
    "鹿児島港-桜島港": ([130.5632, 31.5968], [130.5993, 31.5924]), "岡村港-今治港": ([132.8843, 34.1842], [133.0059, 34.0708]), "久里浜港-金谷港": ([139.7152, 35.2206], [139.8177, 35.1694]),
    "知床 相泊(道道87号の終わり)-カムイワッカ(道道93号の、車が入れる終わり)": ([145.3247, 44.1909], [145.1288, 44.1550]), "知床 相泊(道道87号の終わり)-知床五湖": ([145.3247, 44.1909], [145.0803, 44.1210]),
    "知床 羅臼町役場-斜里町ウトロ": ([145.1894, 44.0219], [144.9922, 44.0722]), "日高町 山手町-千栄": ([142.53014, 42.892286], [142.586038, 42.911456]),
    "檜枝岐村役場-片品村役場": ([139.3889, 37.0233], [139.2250, 36.7727]), "立山町役場-大町市役所": ([137.3155, 36.6636], [137.8513, 36.5030]),
    **{f"東京駅-{n}駅": (TOKYO, p) for n, p in {"静岡": [138.3889, 34.9717], "浜松": [137.7346, 34.7038], "豊橋": [137.3817, 34.7629], "名古屋": [136.8815, 35.1709], "京都": [135.7588, 34.9858], "大阪": [135.4959, 34.7025], "神戸": [135.1780, 34.6796],
       "姫路": [134.6905, 34.8269], "岡山": [133.9185, 34.6664], "宇都宮": [139.8984, 36.5591], "郡山": [140.3886, 37.3981], "福島": [140.4597, 37.7543], "仙台": [140.8821, 38.2601], "盛岡": [141.1368, 39.7016], "青森": [140.7341, 40.8290],
       "長野": [138.1887, 36.6430], "新潟": [139.0618, 37.9122], "熱海": [139.0777, 35.1039], "小田原": [139.1555, 35.2564], "甲府": [138.5688, 35.6668], "水戸": [140.4761, 36.3705]}.items()},
}


def named():
    r, out = read.roads(), {n: {} for n in NAMED}
    for label, rules in {"basic": {}, "winter": dict(winter=True), "closed pieces open": dict(private=True), "ferries": dict(ferry="all")}.items():
        net = Network(r, **rules)
        for n, (p, q) in NAMED.items():
            if label != "basic" and p == TOKYO:
                continue
            (i, k), off = net.snap(np.array([p[0], q[0]]), np.array([p[1], q[1]]))
            best = min((net.route(int(a), int(b)) for a, b in ((i, k), (k, i))), key=lambda v: v[3])
            air = float(metres(net.lon[i], net.lat[i], net.lon[k], net.lat[k]))
            keep = thin(best[0], best[1], 15.0)
            v = out[n][label] = dict(air=round(air / 1000, 2), road=round(best[3] / 1000, 1), ratio=round(best[3] / air, 1), moved=[round(float(v)) for v in off], roads=describe(r, *best[:3]),
                                     line=np.round(np.column_stack([best[0][keep], best[1][keep]]), 5).tolist())
            print(label, n, v["air"], v["road"], v["ratio"], v["moved"], flush=True)
        (HERE / "named.json").write_text(json.dumps(out, ensure_ascii=False))


def closed(top=10):
    """The run "all-year closures and unconfirmed roads" of measure.py: the roads of the first `top` pairs of table B by ratio, and 檜枝岐村役場-片品村役場 (NAMED)
    under the basic rules, without CLOSED, and without CLOSED and UNCONFIRMED; and the first pair of the basic run's table A within 20 km by road
    (大分市 佐賀関 - 愛媛県伊方町) under the basic rules and with CUT -> routes-closed.json
    {"B 1000 km ratio all": [pair of result.json with "line", "roads"], "named": {"basic" | "closed" | "closed and unconfirmed": route},
     "A 20 km road all #1": {"basic" | "cut": route}}."""
    r = read.roads()
    runs = json.loads((HERE / "result.json").read_text())["runs"]
    out = {"B 1000 km ratio all": runs[RUN]["B"]["1000 km ratio all"][:top], "named": {}, "A 20 km road all #1": {}}
    hoyo = runs["base"]["A"]["20 km road all"][0]
    for label, rules in (("basic", {}), ("closed", dict(closed=True)), ("closed and unconfirmed", dict(closed=True, unconfirmed=True)), ("cut", dict(cut=True))):
        net = Network(r, **rules)
        todo = ([] if label == "cut" else [(PAIR, NAMED[PAIR])]) + ([(n, (p["a"]["at"], p["b"]["at"])) for n, p in enumerate(out["B 1000 km ratio all"])] if label == "closed and unconfirmed" else []) \
            + ([("hoyo", (hoyo["a"]["at"], hoyo["b"]["at"]))] if label in ("basic", "cut") else [])
        for n, (p, q) in todo:
            (i, k), off = net.snap(np.array([p[0], q[0]]), np.array([p[1], q[1]]))
            x, y, way, m = min((net.route(int(a), int(b)) for a, b in ((i, k), (k, i))), key=lambda v: v[3])
            keep = thin(x, y, 15.0)
            v = dict(air=round(float(metres(net.lon[i], net.lat[i], net.lon[k], net.lat[k])) / 1000, 2), road=round(m / 1000, 1), line=np.round(np.column_stack([x[keep], y[keep]]), 5).tolist(),
                     roads=describe(r, x, y, way))
            if n == PAIR:
                out["named"][label] = dict(v, ratio=round(m / 1000 / v["air"], 2), moved=[round(float(d)) for d in off])
            elif n == "hoyo":
                out["A 20 km road all #1"][label] = dict(v, road=round(m / 1000, 2), pair=f"{hoyo['a']['town']} - {hoyo['b']['town']}")
            else:
                assert abs(v["road"] - out["B 1000 km ratio all"][n]["road"]) < 0.25, (n, v["road"])      # the whole network and the simplified one agree
                out["B 1000 km ratio all"][n].update(line=v["line"], roads=v["roads"])
            print(label, n, v["air"], v["road"], flush=True)
    (HERE / "routes-closed.json").write_text(json.dumps(out, ensure_ascii=False))


PAIR, RUN = "檜枝岐村役場-片品村役場", "all-year closures and unconfirmed roads"


def thin(x, y, tol):
    """Fewer points for a drawing: every point moves less than tol metres (Douglas-Peucker)."""
    k = np.cos(np.radians(y.mean()))
    p = np.column_stack([x * k, y]) * 111_000
    keep, todo = np.zeros(len(x), bool), [(0, len(x) - 1)]
    keep[[0, -1]] = True
    while todo:
        a, b = todo.pop()
        if b - a < 2:
            continue
        d = p[b] - p[a]
        n = np.hypot(*d)
        q = p[a + 1:b] - p[a]
        e = np.abs(q[:, 0] * d[1] - q[:, 1] * d[0]) / n if n > 0 else np.hypot(q[:, 0], q[:, 1])
        m = int(e.argmax())
        if e[m] > tol:
            keep[a + 1 + m] = True
            todo += [(a, a + 1 + m), (a + 1 + m, b)]
    return keep


def describe(r, x, y, way):
    """The roads of a route in order: [name, ref, class, km, tunnel km], short pieces (< 300 m) joined to the one before."""
    w, d = r["way"][way], metres(x[:-1], y[:-1], x[1:], y[1:])
    out = []
    for k in range(len(way)):
        key = (r["text"][w[k, 10]], r["text"][w[k, 11]], CLASSES[w[k, 1]])
        if out and (out[-1][0] == key or d[k] < 1 and len(out) > 1):
            out[-1][1] += d[k]
            out[-1][2] += d[k] * w[k, 8]
        else:
            out.append([key, d[k], d[k] * w[k, 8]])
    big = []
    for key, m, t in out:
        if big and (m < 300 or big[-1][0][:2] == key[:2] and any(key[:2])):
            big[-1][1] += m
            big[-1][2] += t
        else:
            big.append([key, m, t])
    return [[*k, round(m / 1000, 2), round(t / 1000, 2)] for k, m, t in big]


def main():
    t0 = time.time()
    r, res = read.roads(), json.loads((HERE / "result.json").read_text())
    jobs = {}
    for view, name in LISTS:
        for n, p in enumerate(res["runs"]["base"][view].get(name, [])[:TOP]):
            jobs.setdefault((view, *p["a"]["at"], *p["b"]["at"]), dict(p, lists=[]))["lists"].append(f"{view} {name} #{n + 1}")
    jobs = list(jobs.values())
    a, b = (np.array([j[s]["at"] for j in jobs]) for s in "ab")
    for label, rules in OPEN.items():
        net = Network(r, **rules)
        i, di = net.snap(a[:, 0], a[:, 1])
        k, dk = net.snap(b[:, 0], b[:, 1])
        for n, j in enumerate(jobs):
            best = min((net.route(int(p), int(q)) for p, q in ((i[n], k[n]), (k[n], i[n]))), key=lambda v: v[3])
            x, y, way, m = best
            j.setdefault("km", {})[label] = round(m / 1000, 1) if np.isfinite(m) else None
            if np.isfinite(m) and label in ("basic", "tracks and closed roads", "ferries"):
                keep = thin(x, y, 15.0)
                j.setdefault("line", {})[label] = np.round(np.column_stack([x[keep], y[keep]]), 5).tolist()
                j.setdefault("roads", {})[label] = describe(r, x, y, way)
        print(f"[{time.time() - t0:5.0f} s] {label}", flush=True)
    for j in jobs:
        assert abs(j["km"]["basic"] - j["road"]) < 0.25, (j["a"], j["b"], j["km"], j["road"])      # the whole network and the simplified one agree
    (HERE / "routes.json").write_text(json.dumps(jobs, ensure_ascii=False))
    print(len(jobs), "routes")


if __name__ == "__main__":
    named() if sys.argv[1:] == ["named"] else closed() if sys.argv[1:] == ["closed"] else main()
