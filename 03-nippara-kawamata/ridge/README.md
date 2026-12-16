# One pair of places with a ridge between them: how it was measured

This folder turns open data into the numbers of one video: 日原 (東京都奥多摩町) and 川俣 (埼玉県秩父市) are 8.6 km apart in a straight line and 69.4 km apart by road.
It is the "method of making the alterations" that ODbL 1.0, section 4.6, asks for.

```sh
uv run measure.py          # raw data -> result.json and ../tables.md (downloads about 3 GB the first time; then about 8 minutes)
uv run measure.py check    # self-checks only: climbing, distances along a line, a known height, the foot network
```

Files go to `~/.cache/mapmonkey02`, or to the folder in the environment variable `DETOUR_CACHE`.

## What it measures

1. The straight line and the shortest road for a normal car, with the same rules as "Close in a straight line, far by road" (`read.py` and `graph.py` are the same files).
2. The height of the ground under the straight line.
3. What changes when forest roads, closed roads and gates are counted as open, and where the forest roads of the two sides come closest to each other.
4. The shortest way on foot in the map data: length and climb. This is a measurement of the data. It is not a suggestion to walk there.
5. Every other pair of inhabited 1 km cells within 10 km of each other in the mountains around (30 km from the middle).

The rules are in `definitions.md`, next to this folder. They were fixed before the first distance was measured. What was added after the first results is marked in `tables.md`.

## Data

| Data | Used for | Terms |
|---|---|---|
| OpenStreetMap, Geofabrik's extract of Japan (data of 2026-12-11T21:21:20Z) | roads, paths, gates, stations, names | © OpenStreetMap contributors, ODbL 1.0, https://www.openstreetmap.org/copyright |
| 2020 Population Census of Japan, grid square statistics (e-Stat; T001140, T001142) | where people live | https://www.e-stat.go.jp/terms-of-use |
| National Land Numerical Information, administrative areas N03, 1 January 2026 (MLIT) | municipal borders | CC BY 4.0, https://nlftp.mlit.go.jp/ksj/gml/datalist/KsjTmplt-N03-2026.html |
| 標高タイル (dem_png), Geospatial Information Authority of Japan | heights | Public Data License 1.0, https://www.gsi.go.jp/kikakuchousei/kikakuchousei40182.html |

`result.json` is made from OpenStreetMap and is therefore under the ODbL 1.0 as well.
The distances are calculations from these data. They are not official figures of any government office.
