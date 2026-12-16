# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy", "scipy", "numba"]
# ///
"""The roads as a network, and the shortest way on it.
    Network(roads, **rules)   the ways a car may use under these rules, cut at what stops a car
    .snap(lon, lat)           the nearest point of a road that belongs to a network of at least 5 km on which a car can go and come back
    .far(points, start, end)  the shortest distance from every point to its partners (Dijkstra, one run for each point, all cores)
    .route(a, b)              one shortest way, point by point, on the network before it was simplified
    python graph.py           self-check against scipy on a random network"""
import numba as nb
import numpy as np
from read import FERRY, SERVICE, TRACK, metres

W = {c: i for i, c in enumerate(["id", "cls", "may", "oneway", "narrow", "paved", "rindo", "cold", "tunnel", "toll", "name", "ref"])}
LEAST = 5000.0                   # metres of road: a smaller piece of network is a yard, not a place
REACH = 1500.0                   # metres from a place to its road
# Roads that an official list names as closed all year and that OpenStreetMap does not mark (read 2026-12-16): the OpenStreetMap ways of each.
# Rule closed=True leaves them out. 栃木県道350号: the whole of it from where it leaves 県道249 (139.54455, 36.91321) to way 892348294, which
# crosses the prefecture border; the list's PDF: 延長 10,400 m, 全面通行止, 平成30年7月29日 9:00 から, 路肩崩落, 解除予定 未定.
CLOSED = {
    "栃木県道350号 栗山舘岩線, 日光市川俣 (馬坂林道 分岐) から 福島県境まで, 通年通行止め中: 栃木県 日光土木事務所, https://www.pref.tochigi.lg.jp/h53/kiseikukan.html, "
    "「令和8(2026)年12月1日更新」の一覧の5行目":
        [191081164, 191081174, 191081176, 892348293, 191081175, 191081173, 191081171, 892348299, 191081166, 892348298, 892348297, 191081165, 892348296, 892348294],
}
# Roads that OpenStreetMap shows open, that no official notice confirms can be driven, and that every report found says a car cannot pass (read 2026-12-16).
# Rule unconfirmed=True leaves them out. They are not called closed: no official list names them.
UNCONFIRMED = {
    "安ヶ森林道 and 林道安ヶ森線, 日光市栗山 - 南会津町 (安ヶ森峠), 15.0 km: manager 日光市栗山行政センター, status given nowhere (栃木県 https://www.pref.tochigi.lg.jp/h53/toiawase_o.html); "
    "reports: collapses 2014-2017 and 2022 「四輪車通行を考えると10数箇所の修繕が必要」, 2023 「廃道まっしぐら」, 2024 only off-road motorbikes "
    "(https://www.rindo21.com/kanto/totigi_kuriyama/hukusima_totigi_masusawayasugamori/), 2025-06-06 「ここで通行止め」 on the 栃木 side (acchidayo.com, 栃木の峠 #43)":
        [107523157, 107523294, 107523717, 107524089, 107526853, 107528055, 107528362, 215086181, 215086201, 215086222, 215086226, 215086252, 215086260, 215086262, 215086308,
         215086378, 215086392, 924226110, 924226111],
}
# A closure of part of a way, read 2026-12-16 at 日本道路交通情報センター (https://www.jartic.or.jp/): the road points of OpenStreetMap (lon, lat of the data of
# 12 December 2026) within 25 m of the closed stretch. Rule cut=True makes them stops, as a barrier is. Only the points are here, no data of the source.
CUT = {
    "県道635号 佐賀関循環線, 大分市佐賀関漁港付近, about 0.3 km, 「災害」, 通行止 (日本道路交通情報センター, 2026-12-16)":
        [[131.8769145, 33.2458114], [131.8769468, 33.2459292], [131.8769512, 33.2461422], [131.8771685, 33.2460235], [131.8774159, 33.2461287], [131.8775335, 33.2464502],
         [131.877624, 33.2461712], [131.8783258, 33.2462519], [131.8787338, 33.2462109], [131.8788207, 33.2461981], [131.8789038, 33.2461829], [131.8792324, 33.2460713],
         [131.8800342, 33.2457644], [131.8801366, 33.245774], [131.8801617, 33.2457764], [131.8802175, 33.2458152], [131.8804258, 33.2459601], [131.8804339, 33.2459652],
         [131.880589, 33.2460623]],
}


@nb.njit(cache=True)
def _leaves(start, to, size, keep):
    """Cut off dead ends again and again (a shortest way between two kept points never enters one). Undirected network; size = neighbours."""
    gone = np.zeros(len(size), np.bool_)
    todo = [i for i in range(len(size)) if size[i] == 1 and not keep[i]]
    while todo:
        i = todo.pop()
        if gone[i] or size[i] != 1:
            continue
        gone[i] = True
        for k in range(start[i], start[i + 1]):
            j = to[k]
            if not gone[j]:
                size[j] -= 1
                if size[j] == 1 and not keep[j]:
                    todo.append(j)
    return gone


@nb.njit(cache=True)
def _chains(start, to, km, keep):
    """Join the pieces between two kept points into one edge. Every other point has one way in and out (or one each way)."""
    a, b, d = [], [], []
    for i in range(len(keep)):
        if not keep[i]:
            continue
        for k in range(start[i], start[i + 1]):
            p, j, s = i, to[k], km[k]
            while not keep[j]:
                for m in range(start[j], start[j + 1]):
                    if to[m] != p:
                        p, j, s = j, to[m], s + km[m]
                        break
                else:
                    break
            if keep[j] and j != i:
                a.append(i)
                b.append(j)
                d.append(s)
    return np.array(a, np.int64), np.array(b, np.int64), np.array(d, np.float64)


@nb.njit(cache=True)
def _push(hk, hv, n, k, v):
    i = n
    while i > 0:
        p = (i - 1) >> 2
        if hk[p] <= k:
            break
        hk[i], hv[i] = hk[p], hv[p]
        i = p
    hk[i], hv[i] = k, v
    return n + 1


@nb.njit(cache=True)
def _pop(hk, hv, n):
    n -= 1
    k, v, i = hk[n], hv[n], 0
    while True:
        c = 4 * i + 1
        if c >= n:
            break
        m = c
        for j in range(c + 1, min(c + 4, n)):
            if hk[j] < hk[m]:
                m = j
        if hk[m] >= k:
            break
        hk[i], hv[i] = hk[m], hv[m]
        i = m
    hk[i], hv[i] = k, v
    return n


@nb.njit(parallel=True, cache=True)
def _far(start, to, km, source, first, want, out, threads, most):
    """Dijkstra from source[i] until every point of want[first[i]:first[i+1]] is reached; out gets the distances."""
    n = len(start) - 1
    dist = np.full((threads, n), np.float32(np.inf), np.float32)
    mark = np.zeros((threads, n), np.uint8)
    for i in nb.prange(len(source)):
        t = nb.get_thread_id()
        D, M = dist[t], mark[t]
        left = 0
        for k in range(first[i], first[i + 1]):
            if not M[want[k]]:
                M[want[k]] = 1
                left += 1
        hk, hv, m = np.empty(4096, np.float32), np.empty(4096, np.int32), 0
        seen = [np.int32(source[i])]
        D[source[i]] = 0
        m = _push(hk, hv, m, np.float32(0), source[i])
        while m and left:
            k, v = hk[0], hv[0]
            m = _pop(hk, hv, m)
            if k > D[v]:
                continue
            if k > most:
                break
            if M[v]:
                M[v] = 0
                left -= 1
            for e in range(start[v], start[v + 1]):
                w, s = to[e], k + km[e]
                if s < D[w]:
                    if D[w] == np.inf:
                        seen.append(w)
                    D[w] = s
                    if m == len(hk):
                        hk, hv = np.concatenate((hk, np.empty(m, np.float32))), np.concatenate((hv, np.empty(m, np.int32)))
                    m = _push(hk, hv, m, s, w)
        for k in range(first[i], first[i + 1]):
            out[k] = D[want[k]] if not M[want[k]] else np.inf
            M[want[k]] = 0
        for v in seen:
            D[v] = np.inf


@nb.njit(cache=True)
def _route(start, to, km, a, b):
    """The points of one shortest way from a to b, and its length (double precision)."""
    D, P = np.full(len(start) - 1, np.inf), np.full(len(start) - 1, -1, np.int32)
    hk, hv, m = np.empty(1 << 16, np.float64), np.empty(1 << 16, np.int32), 0
    D[a] = 0
    m = _push(hk, hv, m, 0.0, a)
    while m:
        k, v = hk[0], hv[0]
        m = _pop(hk, hv, m)
        if v == b:
            break
        if k > D[v]:
            continue
        for e in range(start[v], start[v + 1]):
            w, s = to[e], k + km[e]
            if s < D[w]:
                D[w], P[w] = s, v
                if m == len(hk):
                    hk, hv = np.concatenate((hk, np.empty(m, np.float64))), np.concatenate((hv, np.empty(m, np.int32)))
                m = _push(hk, hv, m, s, w)
    out = [np.int32(b)]
    while out[-1] != a and P[out[-1]] >= 0:
        out.append(P[out[-1]])
    return np.array(out[::-1]), D[b]


@nb.njit(cache=True)
def _rows(a, n):
    s = np.zeros(n + 1, np.int64)
    for v in a:
        s[v + 1] += 1
    return np.cumsum(s)


def csr(a, b, d, n):
    """Directed edges sorted by their start, only the shortest of two parallel ones."""
    o = np.lexsort((d, b, a))
    a, b, d = a[o], b[o], d[o]
    one = np.ones(len(a), bool)
    one[1:] = (a[1:] != a[:-1]) | (b[1:] != b[:-1])
    a, b, d = a[one], b[one], d[one]
    return _rows(a, n), b, d, a


def zorder(lon, lat):
    """Points that are near each other get near numbers (faster memory)."""
    x, y = ((lon - 120) * 2000).astype(np.uint64), ((lat - 20) * 2000).astype(np.uint64)
    z = np.zeros(len(x), np.uint64)
    for i in range(17):
        z |= ((x >> np.uint64(i)) & np.uint64(1)) << np.uint64(2 * i) | ((y >> np.uint64(i)) & np.uint64(1)) << np.uint64(2 * i + 1)
    return np.argsort(z, kind="stable")


class Network:
    """Rules (the first value is the basic one): track None | "paved" | "all"; private False | True (ignore who may pass); gates True (open) | False;
    winter False | True (closed where the map says so); rindo True | False (leave out what is named 林道); service True | False; oneway True | False;
    ferry None | "yes" (only where a car is written) | "all" (also where nothing is written); closed False | True (leave out the roads of CLOSED);
    unconfirmed False | True (leave out the roads of UNCONFIRMED); cut False | True (the points of CUT stop a car)."""

    def __init__(self, r, track=None, private=False, gates=True, winter=False, rindo=True, service=True, oneway=True, ferry=None, closed=False, unconfirmed=False,
                 cut=False):
        w = r["way"]
        c = {k: w[:, i] for k, i in W.items()}
        ok = (c["cls"] < TRACK) & ((c["cls"] != SERVICE) | ((c["narrow"] == 0) & service))
        if track:
            ok |= (c["cls"] == TRACK) & ((c["paved"] == 1) | (track == "all"))
        if not private:
            ok &= c["may"] != 2
        if ferry:
            ok = ok & (c["cls"] != FERRY) | (c["cls"] == FERRY) & ((c["may"] == 1) | (ferry == "all") & (c["may"] == 0))
        if winter:
            ok &= c["cold"] == 0
        if not rindo:
            ok &= c["rindo"] == 0
        for on, table in ((closed, CLOSED), (unconfirmed, UNCONFIRMED)):
            if on:
                shut = np.isin(c["id"], [i for ids in table.values() for i in ids])
                assert shut.sum() == sum(len(ids) for ids in table.values()), "a way of CLOSED or UNCONFIRMED is not in the data"
                ok &= ~shut
        # points -> directed edges
        start, node = r["start"], r["node"]
        way = np.repeat(np.arange(len(w)), np.diff(start))
        last = np.zeros(len(node), bool)
        last[start[1:] - 1] = True
        i = np.flatnonzero(~last & ok[way])
        a, b, way = node[i], node[i + 1], way[i]
        g = r["gate"]
        stop = np.zeros(len(r["lon"]), bool)
        stop[g[(g[:, 1] == 1) | (not private) & (g[:, 1] == 3) | (not gates) & (g[:, 1] == 2) | bool(winter) & (g[:, 2] == 1), 0]] = True
        if cut:
            want = [p for pts in CUT.values() for p in pts]
            key = lambda x, y: np.round(np.asarray(x) * 1e7).astype(np.int64) * 10 ** 10 + np.round(np.asarray(y) * 1e7).astype(np.int64)   # noqa: E731
            hit = np.isin(key(r["lon"], r["lat"]), key([p[0] for p in want], [p[1] for p in want]))
            assert hit.sum() >= len(want), "a point of CUT is not a road point of the data"
            stop[hit] = True
        ok = ~stop[a] & ~stop[b] & (a != b)
        a, b, way = a[ok], b[ok], way[ok]
        used, inv = np.unique(np.concatenate([a, b]), return_inverse=True)
        o = zorder(r["lon"][used], r["lat"][used])
        rank = np.empty(len(o), np.int64)
        rank[o] = np.arange(len(o))
        self.point, n = used[o], len(used)                       # number in roads["lon"] of every point of the network
        self.lon, self.lat = r["lon"][self.point], r["lat"][self.point]
        a, b = rank[inv[:len(a)]], rank[inv[len(a):]]
        d = metres(self.lon[a], self.lat[a], self.lon[b], self.lat[b])
        one = c["oneway"][way] if oneway else np.zeros(len(way), int)
        fwd, back = one >= 0, one <= 0
        self.metres_of_road = float(d.sum())
        ea, eb, ed, ew = np.concatenate([a[fwd], b[back]]), np.concatenate([b[fwd], a[back]]), np.concatenate([d[fwd], d[back]]), np.concatenate([way[fwd], way[back]])
        self.start, self.to, self.km, src = csr(ea, eb, ed, n)
        self._edge = (ea, eb, ew)
        # the pieces on which a car can go and come back
        from scipy.sparse import csr_matrix
        from scipy.sparse.csgraph import connected_components
        _, self.piece = connected_components(csr_matrix((np.ones(len(self.to), np.int8), self.to, self.start), shape=(n, n)), directed=True, connection="strong")
        inside = self.piece[a] == self.piece[b]
        self.piece_m = np.bincount(self.piece[a[inside]], d[inside], minlength=self.piece.max() + 1)
        self.src, self.n = src, n
        self.big = np.flatnonzero(self.piece_m[self.piece] >= LEAST)

    def snap(self, lon, lat):
        """(point of the network or -1, metres to it) for each place."""
        from scipy.spatial import cKDTree
        k = np.cos(np.radians(36)) * 111320                       # a search in a flat picture first, then the real distance of the 8 nearest
        f = lambda x, y: np.column_stack([x * k, y * 110990])    # noqa: E731
        if not hasattr(self, "tree"):
            self.tree = cKDTree(f(self.lon[self.big], self.lat[self.big]), balanced_tree=False, compact_nodes=False)
        _, j = self.tree.query(f(lon, lat), 8, workers=-1)
        d = metres(np.asarray(lon)[:, None], np.asarray(lat)[:, None], self.lon[self.big[j]], self.lat[self.big[j]])
        m = d.argmin(1)
        d, j = d[np.arange(len(m)), m], self.big[j[np.arange(len(m)), m]]
        return np.where(d <= REACH, j, -1), d

    def simple(self, keep):
        """The network without dead ends and without points on the way; keep = points that must stay."""
        n = self.n
        a, b = np.minimum(self.src, self.to), np.maximum(self.src, self.to)
        u = np.unique(a * n + b)
        a, b = u // n, u % n
        s, t, _, _ = csr(np.concatenate([a, b]), np.concatenate([b, a]), np.zeros(2 * len(a)), n)
        must = np.zeros(n, bool)
        must[keep] = True
        must[self.piece_m[self.piece] < LEAST] = False
        size = np.diff(s)
        gone = _leaves(s, t, size, must) | (self.piece_m[self.piece] < LEAST)
        e = ~gone[self.src] & ~gone[self.to] & (self.piece[self.src] == self.piece[self.to])
        a, b, d = self.src[e], self.to[e], self.km[e]
        out, into = np.bincount(a, minlength=n), np.bincount(b, minlength=n)
        u = np.unique(np.minimum(a, b) * n + np.maximum(a, b))
        both = np.bincount(u // n, minlength=n) + np.bincount(u % n, minlength=n)
        stay = must | ~gone & ~((both == 2) & (out == into) & (out >= 1))
        # a one-way ring that meets only itself cannot lead anywhere; a point with one way in and one way back to the same side stays
        s, t, d, _ = csr(a, b, d, n)
        a, b, d = _chains(s, t, d, stay)
        k = np.flatnonzero(stay)
        new = np.full(n, -1, np.int64)
        new[k] = np.arange(len(k))
        s, t, d, _ = csr(new[a], new[b], d, len(k))
        return s, t.astype(np.int32), d.astype(np.float32), new

    def far(self, at, first, partner, most=np.inf):
        """at = point of each place; partner[first[i]:first[i+1]] = the places wanted from place i. Metres; inf where no road leads."""
        s, t, d, new = self.simple(np.unique(at[at >= 0]))
        out = np.full(len(partner), np.inf, np.float32)
        here = np.flatnonzero((at >= 0) & (np.diff(first) > 0))
        # only partners on the same piece: the others are never reached, and the search would walk the whole island for them
        same = self.piece[at[np.repeat(np.arange(len(at)), np.diff(first))]] == self.piece[at[partner]]
        idx = np.flatnonzero(same & (np.repeat(at, np.diff(first)) >= 0) & (at[partner] >= 0))
        row = np.repeat(np.arange(len(at)), np.diff(first))[idx]
        f = np.zeros(len(at) + 1, np.int64)
        np.add.at(f, row + 1, 1)
        f = np.cumsum(f)
        here = np.flatnonzero(np.diff(f) > 0)
        here = here[np.argsort(new[at[here]])]
        order = np.concatenate([np.arange(f[i], f[i + 1]) for i in here]) if len(here) else np.zeros(0, int)
        ff = np.concatenate([[0], np.cumsum(np.diff(f)[here])])
        got = np.full(len(idx), np.inf, np.float32)
        nb.set_parallel_chunksize(16)
        _far(s, t, d, new[at[here]].astype(np.int32), ff, new[at[partner[idx[order]]]].astype(np.int32), got, nb.get_num_threads(), np.float32(most))
        out[idx[order]] = got
        self.size = (len(s) - 1, len(t))
        return out

    def route(self, a, b):
        """(lon, lat, number of the way of every piece, metres) of a shortest way from point a to point b."""
        p, d = _route(self.start, self.to, self.km, a, b)
        if not hasattr(self, "_key"):
            ea, eb, ew = self._edge
            k = ea * self.n + eb
            m = metres(self.lon[ea], self.lat[ea], self.lon[eb], self.lat[eb])
            o = np.lexsort((m, k))
            self._key, self._way = k[o], ew[o]
        return self.lon[p], self.lat[p], self._way[np.searchsorted(self._key, p[:-1].astype(np.int64) * self.n + p[1:])], d


def check():
    """Random one-way and two-way roads on a small map: the same distances as scipy's Dijkstra on the whole network."""
    from scipy.sparse import csr_matrix
    from scipy.sparse.csgraph import dijkstra
    rng = np.random.default_rng(3)
    n = 4000
    lon, lat = 135 + rng.random(n) * 0.5, 35 + rng.random(n) * 0.5
    from scipy.spatial import cKDTree
    _, j = cKDTree(np.column_stack([lon, lat])).query(np.column_stack([lon, lat]), 4)
    ways, start, node = [], [0], []
    for i in range(n):
        for k in j[i, 1:]:
            if rng.random() < 0.9:
                mid = len(lon)
                lon, lat = np.append(lon, (lon[i] + lon[k]) / 2 + 0.001), np.append(lat, (lat[i] + lat[k]) / 2)
                node += [i, mid, int(k)]
                start.append(len(node))
                ways.append([len(ways), 4, 0, int(rng.choice([0, 0, 0, 1, -1])), 0, 0, 0, 0, 0, 0, 0, 0])
    r = dict(way=np.array(ways), start=np.array(start), node=np.array(node, np.int32), lon=lon, lat=lat, gate=np.array([[5, 1, 0], [9, 2, 0]]))
    g = Network(r)
    at, d = g.snap(135 + rng.random(60) * 0.5, 35 + rng.random(60) * 0.5)
    first, partner = np.arange(61) * 60, np.tile(np.arange(60), 60)
    out = g.far(at, first, partner).reshape(60, 60)
    ok = at >= 0
    real = dijkstra(csr_matrix((g.km, g.to, g.start), shape=(g.n, g.n)), indices=at[ok])[:, at[ok]]
    same = g.piece[at[ok]][:, None] == g.piece[at[ok]][None]
    assert ok.sum() > 40 and same.mean() > 0.5
    assert np.allclose(out[ok][:, ok][same], real[same], rtol=1e-5), np.abs(out[ok][:, ok][same] - real[same]).max()
    assert np.isinf(out[ok][:, ok][~same]).all()
    i, k = np.argwhere(same & np.isfinite(real) & (real > 0))[7]
    x, y, w, m = g.route(at[ok][i], at[ok][k])
    assert abs(m - real[i, k]) < 1e-3 and abs(metres(x[:-1], y[:-1], x[1:], y[1:]).sum() - m) < 1e-3
    print("graph.py ok:", ok.sum(), "places,", int(same.sum()), "pairs")


if __name__ == "__main__":
    check()
