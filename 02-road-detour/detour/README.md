# Close in a straight line, far by road: how it was measured

This folder turns open data into the table behind one video: which two places in Japan are near each other in a straight line and far apart by road.
It is the "method of making the alterations" that ODbL 1.0, section 4.6, asks for. Nothing else is needed to make the table again.

```sh
uv run measure.py        # raw data -> result.json: the basic run, 13 changes of one rule, 4 changes of the town halls
                         # (downloads about 3 GB the first time; then about 95 minutes, 20 to 25 GB of memory)
uv run routes.py         # the roads of the top pairs -> routes.json (about 25 minutes)
uv run routes.py named   # ports, the road ends of 知床, comparisons from 東京駅 -> named.json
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

## Data

| Data | Used for | Terms |
|---|---|---|
| OpenStreetMap, Geofabrik's extract of Japan | roads, gates, ferries, town halls, names of settlements | © OpenStreetMap contributors, ODbL 1.0, https://www.openstreetmap.org/copyright |
| 2020 Population Census of Japan, grid square statistics (Statistics Bureau, e-Stat; T001140 1 km, T001142 250 m) | where people live | https://www.e-stat.go.jp/terms-of-use |
| National Land Numerical Information, administrative areas N03, 1 January 2026 (MLIT) | which municipalities share a border; where land ends | CC BY 4.0, https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N03-2026.html |
| Place-name search of the Geospatial Information Authority of Japan (59 town halls in `halls-fixed.json`) | town halls that OpenStreetMap does not have, or has more than 1 km away | Public Data License 1.0, https://www.gsi.go.jp/kikakuchousei/kikakuchousei40182.html |

`result.json`, `routes.json` and `named.json` are made from OpenStreetMap and are therefore under the ODbL 1.0 as well.
The distances are calculations from these data. They are not official figures of any government office.
