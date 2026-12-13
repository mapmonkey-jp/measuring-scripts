# 直線なら近いのに、車だと遠い / Close in a straight line, far by road

(English below)

直線で 10 km より近い2つの場所のうち、車で走れる道がいちばん長いのはどこか。それを日本全国で測ったときの、決まりとプログラムです。

## 中身

| ファイル | 何か |
|---|---|
| `definitions.md` | 測り方の決まり。どの道を数えるか、「場所」と「隣」をどう決めるか、順位のつけ方 |
| `detour/` | 測るプログラム(Python)。`detour/README.md` に、くわしい説明(英語) |
| `detour/halls-fixed.json` | 役所の場所を直した表(59か所) |

**決まりは、測る前に書きました。** `definitions.md` を書き終えたのは 2026年12月12日 23時37分(日本時間)で、道の距離を1つも計算する前です。そのあと、書きかえていません。決まりを変えて試した結果は「感度」として、別に出します。

## 動かし方

[uv](https://docs.astral.sh/uv/) が要ります。ほかの部品は uv が入れます。

```sh
cd detour
uv run measure.py check && uv run graph.py   # プログラムの自己テスト(1分ほど)
uv run measure.py                            # データを集めて測る -> result.json
uv run routes.py && uv run routes.py named   # 上位の組の道すじ -> routes.json、named.json
python3 tables.py                            # 表にする -> ../tables.md
```

はじめの1回は、約 3 GB のデータを自動でダウンロードします。メモリーは 20〜25 GB 使います。30コアの計算機で、測るのに約95分、道すじに約25分かかりました。

動画の数は、2026年12月12日の OpenStreetMap で測ったものです。プログラムは、いちばん新しい OpenStreetMap を取ってくるので、道が変わっていれば、数も少し変わります。

測った結果のファイル(`result.json` など)は、ここには置いていません。プログラムを動かすと、できます。

## データの出典と利用条件

- 道、門、フェリー、役所、集落の名前: **© OpenStreetMap contributors**、[ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/)。 https://www.openstreetmap.org/copyright ([Geofabrik](https://download.geofabrik.de/asia/japan.html) の抜き出し)
- 人が住む場所: 「令和2年国勢調査に関する地域メッシュ統計」(総務省統計局)を加工して作成。出典: 政府統計の総合窓口(e-Stat) https://www.e-stat.go.jp/ ([利用規約](https://www.e-stat.go.jp/terms-of-use))
- 市区町村の境: 国土交通省 国土数値情報ダウンロードサイト(行政区域) https://nlftp.mlit.go.jp/ksj/ を加工して作成、[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
- `detour/halls-fixed.json`: 国土地理院 地名検索の結果(役所の場所)を加工して作成。 https://maps.gsi.go.jp/ ([公共データ利用規約 第1.0版](https://www.gsi.go.jp/kikakuchousei/kikakuchousei40182.html))

プログラムが作る `result.json`、`routes.json`、`named.json` は、OpenStreetMap から作ったデータベースなので、人に渡すときは ODbL 1.0 のまま渡してください。
道の距離は、このデータから計算したもので、国や道路の管理者の発表ではありません。

---

# English

Of all pairs of places in Japan that are less than 10 km apart in a straight line, which are farthest apart by a road a car can use? These are the rules and the programs that measured it.

| File | What it is |
|---|---|
| `definitions.md` | the rules (in Japanese): which roads count, what a place and a neighbour are, how pairs are ranked |
| `detour/` | the programs (Python), with their own `README.md` in English |
| `detour/halls-fixed.json` | corrected positions of 59 town halls |

**The rules were fixed before measuring.** `definitions.md` was finished on 12 December 2026 at 23:37 Japan time, before a single road distance was computed, and has not been changed since. Results under changed rules are reported apart from the ranking, as a sensitivity check.

To run it you need [uv](https://docs.astral.sh/uv/); it installs the other packages.

```sh
cd detour
uv run measure.py check && uv run graph.py   # self-checks (about a minute)
uv run measure.py                            # collects the data and measures -> result.json
uv run routes.py && uv run routes.py named   # the roads of the top pairs -> routes.json, named.json
python3 tables.py                            # tables -> ../tables.md
```

The first run downloads about 3 GB. It needs 20 to 25 GB of memory. On a computer with 30 cores the measurement took about 95 minutes and the routes about 25 minutes.

The numbers in the video come from OpenStreetMap data of 12 December 2026. The program fetches the newest extract, so the numbers change a little when roads change. The result files are not stored here; the programs make them.

## Data and terms

- Roads, gates, ferries, town halls, names of settlements: **© OpenStreetMap contributors**, [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/), https://www.openstreetmap.org/copyright (extract by [Geofabrik](https://download.geofabrik.de/asia/japan.html))
- Where people live: 2020 Population Census of Japan, grid square statistics, Statistics Bureau, from e-Stat (https://www.e-stat.go.jp/), processed; [terms](https://www.e-stat.go.jp/terms-of-use)
- Borders of municipalities: National Land Numerical Information, administrative areas (https://nlftp.mlit.go.jp/ksj/), Ministry of Land, Infrastructure, Transport and Tourism, processed; [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
- `detour/halls-fixed.json`: place-name search of the Geospatial Information Authority of Japan (https://maps.gsi.go.jp/), processed; [Public Data License 1.0](https://www.gsi.go.jp/kikakuchousei/kikakuchousei40182.html)

`result.json`, `routes.json` and `named.json` are databases made from OpenStreetMap: if you pass them on, pass them on under the ODbL 1.0.
The distances are calculations from these data. They are not official figures of any government office.
