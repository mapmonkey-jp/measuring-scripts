"""result.json, routes.json and named.json as tables one can read -> ../tables.md (plain Python, no packages).
    python3 tables.py"""
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
JA = {"base": "基本", "1 or more people": "1人以上のマス", "50 or more people": "50人以上のマス", "100 or more people": "100人以上のマス", "middle of the cell": "マスの点 = 1 kmのマスの真ん中",
      "paved tracks": "舗装の印がある農道・林道も入れる", "all tracks": "農道・林道(track)を全部入れる", "private and closed roads": "通ってよいかを見ない(私道、許可の要る道、閉鎖中の道も)", "gates closed": "門は全部閉まっている",
      "winter closures": "冬の通行止めが書いてある道を外す", "no 林道": "名前に「林道」がある道を外す", "no service roads": "細い道(service)を外す", "one-way ignored": "一方通行を無視",
      "ferry where a car is written": "フェリー(車が乗れると書いてあるもの)を入れる", "ferry, all not closed to cars": "フェリー(車が不可でないもの全部)を入れる",
      "halls corrected": "役所の場所を国土地理院のデータで直す(59か所)", "halls, borders ignored": "境を見ない(役所どうし20 km以内の全部)", "fullest cell instead of the hall": "役所の代わりに、いちばん人が多いマス"}


def table(head, rows):
    return "\n".join("| " + " | ".join(map(str, r)) + " |" for r in (head, ["---"] * len(head), *rows)) + "\n"


def km(p, q):
    f = math.radians((p[1] + q[1]) / 2)
    return math.hypot((p[0] - q[0]) * 111.32 * math.cos(f), (p[1] - q[1]) * 110.95)


def same(a, b):
    d = lambda p, q: km(p["at"], q["at"]) <= 10   # noqa: E731
    return d(a["a"], b["a"]) and d(a["b"], b["b"]) or d(a["a"], b["b"]) and d(a["b"], b["a"])


def who(e):
    return (e["town"] or "?") + (f"({e['near']})" if e.get("near") else "") + ("" if e.get("hall", True) else "*")


def rows(ps, n, opened=None):
    out = []
    for i, p in enumerate(ps[:n], 1):
        out.append([i, who(p["a"]), who(p["b"]), f"{p['air']:.2f}", f"{p['road']:.1f}", f"{p['ratio']:.1f}", f"{p['road'] - p['air']:.1f}", f"{p['sea']:.1f}"])
        if opened is not None:
            j = opened.get((*p["a"]["at"], *p["b"]["at"]))
            out[-1] += [j["km"][k] if j else "" for k in ("tracks", "closed roads", "ferries")]
    return out


HEAD = ["順位", "端1(近くの地名)", "端2", "直線 km", "道 km", "倍率", "差 km", "海 km"]


def main():
    r = json.loads((HERE / "result.json").read_text())
    R, B = r["runs"], r["runs"]["base"]
    jobs = {(*j["a"]["at"], *j["b"]["at"]): j for j in json.loads((HERE / "routes.json").read_text())} if (HERE / "routes.json").exists() else {}
    out = [f"# 測った表(`detour/tables.py` が書いた。手で直さない)\n\nOpenStreetMap のデータの時刻: {r['stamp']}。車で走れる道(行きと帰りを別の線で数えた所もある): {r['road_km']:,} km。\n© OpenStreetMap contributors(ODbL 1.0)\n"]
    more = HEAD + ["農道・林道を入れると", "閉鎖中の道も通ると", "フェリー(車が乗れると書いてあるもの)で"]
    for lim in (10, 5, 20):
        for w, t in (("all", "全部の組"), ("land", "海をまたがない組")):
            out += [f"## A. 集落、直線 {lim} km 以内、{t}: 道が長い順\n", table(more, rows(B["A"][f"{lim} km road {w}"], 20, jobs))]
            if (lim, w) == (10, "all") and jobs and (HERE / "named.json").exists():
                first, pair = (jobs[(*p["a"]["at"], *p["b"]["at"])] for p in (B["A"]["10 km road all"][0], B["A"]["10 km ratio all"][1]))
                near = json.loads((HERE / "named.json").read_text())["鬼池-口之津"]["ferries"]["road"]
                out += [f"注: さいごの列は「車が乗れる」と書いてある航路だけを使う。鬼池 ― 口之津の航路(way 411009793)には、OpenStreetMap で車のことが何も書いていない。だからこの列では使わず、島原 ― 熊本の船で回る道になる: 1位の組は {first['km']['ferries']} km、鬼池 ― 口之津(直線 {pair['air']} km の組)は {pair['km']['ferries']} km。車が不可と書いていない航路を全部使うと、鬼池 ― 口之津は {near} km(下の「名前を決めて測った組」の表)。\n"]
    for w, t in (("all", "全部の組"), ("land", "海をまたがない組")):
        out += [f"## A. 集落、直線 2〜10 km、{t}: 倍率の順\n", table(HEAD, rows(B["A"][f"10 km ratio {w}"], 10))]
    for lim, t in ((20, "直線 20 km 以内"), (10, "直線 10 km 以内"), (30, "直線 30 km 以内"), (1000, "直線の制限なし")):
        for by, u in (("road", "道が長い順"), ("ratio", "倍率の順(直線 3 km 以上)"), ("extra", "差の順")):
            if lim == 20 or by != "road" and lim == 1000 or by == "road" and lim in (10, 30):
                out += [f"## B. 役所、境を接する市区町村、{t}: {u}\n", table(HEAD, rows(B["B"][f"{lim} km {by} all"], 20 if lim == 20 and by == "road" else 10))]
    if "halls corrected" in R:
        out += ["## B. 役所の場所を直した順位(59か所を国土地理院の地名データの場所に替えた)\n"]
        for key, u in (("20 km road all", "直線 20 km 以内、道が長い順"), ("1000 km ratio all", "直線の制限なし、倍率の順"), ("1000 km extra all", "直線の制限なし、差の順")):
            out += [f"### {u}\n", table(HEAD, rows(R["halls corrected"]["B"][key], 20 if key[:2] == "20" else 10))]
    out += ["(* = 役所が OpenStreetMap に見つからず、いちばん人が多いマスで代えた)\n"]

    out += ["## 全国の数(集落、組は1回だけ数える)\n"]
    rs = []
    for lim, v in B["A"]["nation"].items():
        on = v["pairs"] - v["no_road"]
        rs.append([lim, f"{v['pairs']:,}", f"{v['no_road']:,}", v["median_ratio"], f"{v['ratio_3']:,} ({v['ratio_3'] / on:.2%})", f"{v['ratio_5']:,} ({v['ratio_5'] / on:.2%})"] + [f"{v[f'road_{k}']['pairs']:,}組、{v[f'road_{k}']['cells']:,}マス、{v[f'road_{k}']['people']:,}人" for k in (30, 50, 100)])
    out += [table(["直線", "組", "道でつながらない組", "倍率の真ん中", "3倍以上", "5倍以上", "道 30 km 以上", "道 50 km 以上", "道 100 km 以上"], rs), f"使ったマス {B['A']['cells']['used']:,}、うち 1.5 km 以内に道が無くて外したマス {B['A']['cells']['no_road_near']}\n"]

    for v, key, t in (("A", "10 km road all", "A 集落、10 km以内、全部の組"), ("A", "10 km road land", "A 集落、10 km以内、海をまたがない組"), ("B", "20 km road all", "B 役所、20 km以内")):
        out += [f"## 感度: {t}\n"]
        base, rs = B[v][key], []
        for name, run in R.items():
            if v not in run or key not in run[v]:
                continue
            p = run[v][key]
            hit = lambda n: sum(any(same(a, b) for b in p[:n]) for a in base[:n])   # noqa: E731
            f = p[0]
            rs.append([JA.get(name, name), f"{who(f['a'])} - {who(f['b'])}", f"{f['air']:.1f} → {f['road']:.1f}", "同じ" if same(base[0], f) else "**変わる**", f"{hit(5)} / 5", f"{hit(10)} / 10"])
        out += [table(["変えたこと", "1位", "直線 → 道 km", "1位は", "上位5に残る", "上位10に残る"], rs)]

    if (HERE / "named.json").exists():
        out += ["## 名前を決めて測った組(`routes.py named`)\n"]
        n = json.loads((HERE / "named.json").read_text())
        out += [table(["組", "直線 km", "道 km", "倍率", "冬の通行止めで", "閉鎖中の道も通ると", "フェリー(車が不可でないもの)で"], [[k, v["basic"]["air"], v["basic"]["road"], v["basic"]["ratio"]] + [v[q]["road"] if q in v else "" for q in ("winter", "closed pieces open", "ferries")] for k, v in n.items() if "basic" in v])]
    out += ["## 道の網(人が住むマスの多い順)\n", table(["マス", "道 km", "いちばん人の多いマスの市区町村", "近くの地名"], [[p[0], f"{p[1]:,.0f}", p[2], p[3]] for p in B["A"]["pieces"][:25]])]
    (HERE.parent / "tables.md").write_text("\n".join(out))


if __name__ == "__main__":
    main()
