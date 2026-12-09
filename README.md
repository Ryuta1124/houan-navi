# 法案ナビ

国会で**成立した法律**を、政治に詳しくない人にもわかる言葉で解説するサイトです。
法律ごとに「何が決まった？」「だれに関係ある？」「期待されていること／心配されていること」「どの党が賛成・反対した？」を表示します。

## しくみ

```
GitHub Actions（6時間ごと）
  scripts/fetch_bills.py   衆議院「議案の一覧」から成立した法案を集め、
                           審議経過・本文・国会会議録（趣旨説明や反対意見）を data/raw/ に保存
  scripts/explain.py       まだ解説のない法案を Claude で解説し、data/explained/ に保存
  scripts/build.py         2つをまとめて site/data/bills.json を作る
  → GitHub Pages で site/ を公開
```

- 会議録は審議から数週間おくれて公開されるため、週1回 `fetch_bills.py --minutes` で取り直します。
- 解説は一度作ったら作り直しません（費用を抑えるため）。作り直すときは `python scripts/explain.py --force --only <id>`。
- `scripts/prototype_explanations.py` は、APIキー設定前の試作で使った手書きの解説です。

## 手元で動かす

```powershell
pip install -r requirements.txt
python scripts/fetch_bills.py
python scripts/explain.py      # 要: 環境変数 ANTHROPIC_API_KEY
python scripts/build.py
python -m http.server 8798 --directory site
```

## データの出典

- 衆議院 議案情報 https://www.shugiin.go.jp/internet/itdb_gian.nsf/html/gian/menu.htm
- 国会会議録検索システム API https://kokkai.ndl.go.jp/api.html （連続アクセスを避けるため、1回ごとに数秒あけています）
