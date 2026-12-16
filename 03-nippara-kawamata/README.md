# 直線 8.6 km、車の道は 69 km。日原と川俣の間にあるもの / 8.6 km apart, 69 km by road: what lies between 日原 and 川俣

(English below)

東京都奥多摩町の日原(にっぱら)と、埼玉県秩父市の川俣(かわまた)。直線なら 10 km より近いのに、車の道では、なぜ遠いのか。間に何があるのか。それを測ったときの、決まりとプログラムです。

## 中身

| ファイル | 何か |
|---|---|
| `definitions.md` | 測り方の決まり。この組のために新しく足したもの(尾根の高さ、両側の林道、歩く道、まわりの組)。ほかは2本目の決まり([`../02-road-detour/definitions.md`](../02-road-detour/definitions.md))のまま |
| `ridge/` | 測るプログラム(Python)。`ridge/README.md` に、くわしい説明(英語) |

`ridge/read.py` と `ridge/graph.py` は、2本目の `detour/read.py`、`detour/graph.py` と同じファイルです。

**決まりは、測る前に書きました。** `definitions.md` を書き終えたのは 2026年12月14日 13時30分(日本時間)で、距離を1つも計算する前です。そのあと、書きかえていません。結果を見たあとで足した計算は、結果の表に、そう書いてあります。

## 動かし方

[uv](https://docs.astral.sh/uv/) が要ります。ほかの部品は uv が入れます。

```sh
cd ridge
uv run measure.py check   # プログラムの自己テスト
uv run measure.py         # データを集めて測る -> result.json と ../tables.md
```

はじめの1回は、約 3 GB のデータを自動でダウンロードします。そのあと、測るのに約8分かかりました。

動画の数は、2026年12月12日の OpenStreetMap で測ったものです。プログラムは、いちばん新しい OpenStreetMap を取ってくるので、道が変わっていれば、数も少し変わります。

測った結果のファイル(`result.json`、`tables.md`)は、ここには置いていません。プログラムを動かすと、できます。

## データの出典と利用条件

- 道、歩く道、門、駅、名前: **© OpenStreetMap contributors**、[ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/)。 https://www.openstreetmap.org/copyright ([Geofabrik](https://download.geofabrik.de/asia/japan.html) の抜き出し)
- 人が住む場所: 「令和2年国勢調査に関する地域メッシュ統計」(総務省統計局)を加工して作成。出典: 政府統計の総合窓口(e-Stat) https://www.e-stat.go.jp/ ([利用規約](https://www.e-stat.go.jp/terms-of-use))
- 市区町村の境: 国土交通省 国土数値情報ダウンロードサイト(行政区域、2026年1月1日) https://nlftp.mlit.go.jp/ksj/ を加工して作成、[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
- 高さ: 国土地理院 標高タイル(`dem_png`)を加工して作成。 https://maps.gsi.go.jp/development/demtile.html ([公共データ利用規約 第1.0版](https://www.gsi.go.jp/kikakuchousei/kikakuchousei40182.html))

プログラムが作る `result.json` は、OpenStreetMap から作ったデータベースなので、人に渡すときは ODbL 1.0 のまま渡してください。
道の長さ、高さ、登りは、このデータから計算したもので、国や道路の管理者の発表ではありません。歩く道の長さは、地図のデータの中の道を測ったものです。その道が今通れるかは確かめていません。歩くことを、おすすめするものではありません。

---

# English

日原 (Okutama, Tokyo) and 川俣 (Chichibu, Saitama) are less than 10 km apart in a straight line. Why are they so far apart by road, and what lies between them? These are the rules and the programs that measured it.

| File | What it is |
|---|---|
| `definitions.md` | the rules (in Japanese) added for this pair: the height of the ridge, the forest roads of both sides, the way on foot, the pairs around. Everything else follows the rules of the earlier video, [`../02-road-detour/definitions.md`](../02-road-detour/definitions.md) |
| `ridge/` | the programs (Python), with their own `README.md` in English |

`ridge/read.py` and `ridge/graph.py` are the same files as `detour/read.py` and `detour/graph.py` of the earlier video.

**The rules were fixed before measuring.** `definitions.md` was finished on 14 December 2026 at 13:30 Japan time, before a single distance was computed, and has not been changed since. Calculations added after seeing the results are marked as such in the result tables.

To run it you need [uv](https://docs.astral.sh/uv/); it installs the other packages.

```sh
cd ridge
uv run measure.py check   # self-checks
uv run measure.py         # collects the data and measures -> result.json and ../tables.md
```

The first run downloads about 3 GB. After that, the measurement took about 8 minutes.

The numbers in the video come from OpenStreetMap data of 12 December 2026. The program fetches the newest extract, so the numbers change a little when roads change. The result files (`result.json`, `tables.md`) are not stored here; the program makes them.

## Data and terms

- Roads, paths, gates, stations, names: **© OpenStreetMap contributors**, [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/), https://www.openstreetmap.org/copyright (extract by [Geofabrik](https://download.geofabrik.de/asia/japan.html))
- Where people live: 2020 Population Census of Japan, grid square statistics, Statistics Bureau, from e-Stat (https://www.e-stat.go.jp/), processed; [terms](https://www.e-stat.go.jp/terms-of-use)
- Borders of municipalities: National Land Numerical Information, administrative areas of 1 January 2026 (https://nlftp.mlit.go.jp/ksj/), Ministry of Land, Infrastructure, Transport and Tourism, processed; [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
- Heights: elevation tiles (`dem_png`) of the Geospatial Information Authority of Japan (https://maps.gsi.go.jp/development/demtile.html), processed; [Public Data License 1.0](https://www.gsi.go.jp/kikakuchousei/kikakuchousei40182.html)

`result.json` is a database made from OpenStreetMap: if you pass it on, pass it on under the ODbL 1.0.
The lengths, heights and climbs are calculations from these data. They are not official figures of any government office. The way on foot is a way in the map data; whether it can be walked today was not checked, and this is not a suggestion to walk there.
