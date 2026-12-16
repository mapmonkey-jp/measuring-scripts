# Close in a straight line, far by road: how it was measured

This folder turns open data into the table behind one video: which two places in Japan are near each other in a straight line and far apart by road.
It is the "method of making the alterations" that ODbL 1.0, section 4.6, asks for. Nothing else is needed to make the table again.

```sh
uv run measure.py        # raw data -> result.json: the basic run, 13 changes of one rule, 4 changes of the town halls
                         # (downloads about 3 GB the first time; then about 95 minutes, 20 to 25 GB of memory)
uv run routes.py         # the roads of the top pairs -> routes.json (about 25 minutes)
uv run routes.py named   # ports, the road ends of 知床, comparisons from 東京駅 -> named.json
uv run measure.py "all-year closures"   # the same with the roads that an official list names as closed all year left out (graph.py CLOSED); about 6 minutes
uv run measure.py "all-year closures and unconfirmed roads"   # also without the roads of graph.UNCONFIRMED; about 6 minutes
uv run routes.py closed  # that run's table B, first 10 by ratio; 檜枝岐村役場 - 片品村役場 under the basic rules, without CLOSED, without both;
                         # and 大分市 佐賀関 - 伊方町 (table A, 20 km, first) without and with graph.CUT -> routes-closed.json (about 12 minutes)
python3 tables.py        # all of it as tables -> ../tables.md
uv run measure.py check && uv run graph.py      # self-checks: pairs, distances, and the shortest ways against scipy's Dijkstra
```

Files go to `~/.cache/mapmonkey02`, or to the folder in the environment variable `DETOUR_CACHE`.

## The method in three sentences

1. Every road a normal car may use becomes a network of points and pieces of road with their lengths.
2. Every inhabited 1 km census cell (10 people or more), and every town hall, is moved to its nearest road.
3. From each place a search walks outward along the roads, always from the nearest point reached so far (Dijkstra's method), until it has reached every other place within the chosen straight distance.

The exact rules (which roads, which gates, ferries, one-way streets, what counts as one place) are in `definitions.md`, next to this folder. They were fixed before the first distance was measured.

A second program, written by an AI agent that had not seen this one, gave the same first 15 places. The 71 road distances it was asked for differ by 0.05 km at most.

Known error in the data (OpenStreetMap, 12 December 2026): two pieces of National Route 274 in Hidaka, Hokkaido (ways 526948567 and 526948569) still say that no car may pass. The bridge there was replaced in 2018. The raw ranking shows this pair in 10th place; the video leaves it out.

## Roads that OpenStreetMap shows open but a car cannot use (added 16 December 2026)

OpenStreetMap (the data of 12 December 2026) does not mark every closure. For the video three road sections were left out by hand, each with its own rule of
`graph.Network`. They were read on 16 December 2026. The basic run (`result.json` "base", `routes.json`, `named.json`) is left as it was measured.

| Rule | Left out | Why, and the page | Ways or points |
|---|---|---|---|
| `closed=True` (`graph.CLOSED`) | 栃木県道350号 (栗山舘岩線), 日光市川俣 (the fork to 馬坂林道) to the border of 福島県 | Closed all year since 29 July 2018 (road shoulder collapse, 10.4 km, no date to open). 栃木県 日光土木事務所, https://www.pref.tochigi.lg.jp/h53/kiseikukan.html , the list of 1 December 2026, row 5, and its PDF | 14 ways |
| `unconfirmed=True` (`graph.UNCONFIRMED`) | 安ヶ森林道 and 林道安ヶ森線 (日光市栗山 - 南会津町, 15.0 km) | No official notice says a car can pass. 栃木県's page of roads people ask about, https://www.pref.tochigi.lg.jp/h53/toiawase_o.html , names the manager (日光市栗山行政センター) and gives no state. Every report found says a car cannot pass: collapses from 2014; 2022 「四輪車通行を考えると10数箇所の修繕が必要」; 2023 「廃道まっしぐら」; 2024 only off-road motorbikes; a closure point photographed on 2025-06-06 (https://www.rindo21.com/kanto/totigi_kuriyama/hukusima_totigi_masusawayasugamori/ and others). These roads are not called closed: no official list names them | 19 ways |
| `cut=True` (`graph.CUT`) | 県道635号 (佐賀関循環線) near 佐賀関漁港, 大分市, about 0.3 km | Closed (通行止) for 「災害」 on 16 December 2026, by the list of 日本道路交通情報センター, https://www.jartic.or.jp/ . The list is not copied: `CUT` holds only the OpenStreetMap road points within 25 m of the closed stretch, which become stops as a barrier does | 19 road points |

Results (`routes.py closed`, `routes-closed.json`):

- 福島県檜枝岐村 - 群馬県片品村, town hall to town hall: 135.2 km under the basic rules, 148.8 km with `closed=True`, **164.2 km** with `closed=True` and `unconfirmed=True`
  (5.2 times the straight line of 31.5 km). With both rules the pair is still first in table B by ratio (`measure.py "all-year closures and unconfirmed roads"`; second: 鹿児島市 - 垂水市, 4.0)
  and nothing else of the first 10 changes. The video says 164 km. In winter, when 金精道路 and other roads close too, the road is about 200 km (not measured here).
- 大分市 (佐賀関) - 愛媛県伊方町, the first pair of table A within 20 km by road: 613.5 km under the basic rules, **614.9 km** with `cut=True`; still first (second: 270.6 km).
  The video says 613 km and its description names the closure.

## Data

| Data | Used for | Terms |
|---|---|---|
| OpenStreetMap, Geofabrik's extract of Japan | roads, gates, ferries, town halls, names of settlements | © OpenStreetMap contributors, ODbL 1.0, https://www.openstreetmap.org/copyright |
| 2020 Population Census of Japan, grid square statistics (Statistics Bureau, e-Stat; T001140 1 km, T001142 250 m) | where people live | https://www.e-stat.go.jp/terms-of-use |
| National Land Numerical Information, administrative areas N03, 1 January 2026 (MLIT) | which municipalities share a border; where land ends | CC BY 4.0, https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N03-2026.html |
| Place-name search of the Geospatial Information Authority of Japan (59 town halls in `halls-fixed.json`) | town halls that OpenStreetMap does not have, or has more than 1 km away | Public Data License 1.0, https://www.gsi.go.jp/kikakuchousei/kikakuchousei40182.html |
| The pages of 栃木県 and 日本道路交通情報センター named above (read 16 December 2026) | which road sections are closed or not confirmed (`graph.CLOSED`, `UNCONFIRMED`, `CUT`) | only the facts are used; no text or data of these pages is copied here (the ways and points are OpenStreetMap's) |

`result.json`, `routes.json`, `named.json` and `routes-closed.json` are made from OpenStreetMap and are therefore under the ODbL 1.0 as well.
The distances are calculations from these data. They are not official figures of any government office.
