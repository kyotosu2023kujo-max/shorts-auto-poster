# performance/ — 再生回数・エンゲージメント予想 + 実績比較・ズレ検出

公開前に 24h 後の再生回数をレンジで予想し、翌日以降の実績と突き合わせて
「AI の評価と視聴者の反応のズレ」を検出して予想の重みを調整する。

## ファイル

| ファイル | 役割 |
|---|---|
| `model.py` | 共有モデル。特徴抽出、乗数、重みの更新則。標準ライブラリのみ |
| `predict_views.py` | 公開前の予想。`prediction.json` を出す (パイプラインの Predict ステップ) |
| `compare_views.py` | 毎日の比較・ズレ検出。この VM で cron から回す (vidIQ CLI を使うため) |
| `calibration.json` | 校正の基準値 (2026-12-23、vidIQ で取得) |
| `weights.json` | 審査スコアの重みの初期値 (thumbnail/video ともに 1.0) |
| `channel_videos_2026-12-23.json` | 校正に使った 71 本の動画データ (vidIQ) |
| `backtest.py` / `backtest_report.md` | バックテストとその結果 |

## 予想 (`predict_views.py`)

入力: `pending_scenario.json` (title・hook・field・key_facts・scenes)。
任意で `thumbnail_judgement.json` (judge_thumbnail.py の出力、`best_score` を読む)、
`judge_result.json` (judge_video.py の出力、`overall_score` を読む)、
`trends.json` (トレンド分析の出力。無ければ無しでよい)。

出力 `prediction.json`: 24h 後の再生回数の予想レンジ (low/point/high)、
予想エンゲージメント (いいね・コメント)、使った乗数と根拠、確信度。
パイプラインではアーティファクトにも含める (毎晩の回収で VM に落ちる)。

初期モデルの基準値 (詳細は `calibration.json`):
- 24h 予想の基準: 中心 300 回、レンジ 80〜1200 回。実測 2 本
  (赤い二重線 約 100 回、2026-12-20 の強い動画 約 1170 回) と
  vidIQ trends 曲線 (24h 中央値 250 回) の間を取った判断値。実測 n=2 のため広め。
- 乗数: 固有タイトル x1.10、46〜60 秒 x1.10、審査スコアは 5 点で x1.00・10 点で x1.10
  (重み付き)。分野・フック型は過去動画の情報が無いため x1.0 のまま。
- いいね率 0.247% (161/65,249)、コメントはほぼ 0 (71 本で 2 件)。
- 確信度は v1 では常に low (0.30〜0.40)。

## バックテスト (`backtest.py`)

- 生涯再生回数 (成熟した 56 本を訓練 26 本/テスト 30 本に時系列分割):
  **レンジに入った割合 67% (20/30 本)、中央値の誤差 83 回 (誤差率 9%)**。
  ただし大半の動画が 1000 回前後に密集しているためで、予測の腕前ではない。
  外したのは 1〜600 回の「不発」動画で、タイトル・長さだけでは見分けられない。
- 24h 再生回数 (実測 n=2): 2 本ともレンジ内。レンジが広いからであって検証にはならない。
  24h 実測が 10 本以上たまったらレンジを締め直す。

## 比較・ズレ検出 (`compare_views.py`)

状態ファイルの置き場所: **この VM の `performance/state/`**
(`predictions_log.jsonl`、`actuals.csv`、`weights.json`、`weight_state.json`、
`reports/YYYY-MM-DD.md`、`video_map.json`)。
毎日変わるログをリポジトリにコミットし続けるのを避けるため、VM 側に置く。
リポジトリ側にはコードと校正値・重みの初期値だけを置く。
重みが変わったときは、レポートに明記し、別途 `performance/weights.json` を
リポジトリへプッシュして反映する (予想ステップはリポジトリ版の重みを読む)。

動き:
1. 毎晩の回収で `~/workspace/downloads/artifacts/` に落ちた `prediction.json` を取り込む。
2. 予想から 24h 以上 (および 7 日) 経った動画をタイトル+公開日で突き合わせ
   (合わない場合は `state/video_map.json` に {prediction_id: video_id} を手書きする)。
   実績は vidIQ (`vidiq_channel_videos` 直近 50 本 + 必要なら `vidiq_get_videos_by_ids`)
   で取る。vidIQ が使えないときは `--videos-json` で手元の JSON を渡すか、
   取得を諦めてその旨をレポートに書く。
3. 誤差を `actuals.csv` に追記する (同じ (prediction_id, horizon) は二重に書かない)。
4. ズレ検出の更新則 (`model.update_weights`):
   ある信号 (サムネイル審査 / 動画審査) が「高評価 (スコア 7 以上)」なのに
   レンジ下限を下回る動画が 3 本以上たまり、かつ上振れより多ければ重み x0.9。
   逆に高評価でレンジ上限を上回る動画が続けば重み x1.05。
   重みは 0.5〜1.5 に収める。1 日 1 回、今日初めて見た実績行だけを使って更新する
   (二重カウントしないよう `weight_state.json` で管理)。
5. `state/reports/YYYY-MM-DD.md` にその日の比較結果と重みの調整内容を出す。

## パイプラインへの組み込み

`.github/workflows/pipeline.yml` に「Predict Views」ステップを追加済み
(Build Video の後、Upload の前。`continue-on-error: true` なので予想の失敗で
投稿は止まらない)。`prediction.json` は動画アーティファクトにも含める。

## 毎日の比較チェック用 cron の仕様 (親が作成するもの)

- 実行間隔: 毎日 1 回、21:00 JST
  (毎晩 20:00 ごろの動画アーティファクト回収の後。回収で落ちた prediction.json を読むため)。
- 実行コマンド:
  `python3 ~/workspace/shorts-auto-poster-viral/performance/compare_views.py`
  (state は既定の `performance/state/` を使う)
- 報告先: `performance/state/reports/YYYY-MM-DD.md` にレポートを書く。
  cron の実行結果として、その日の新規実績行数・カバレッジ・重みの変更有無を
  親 (メインエージェント) に渡す。ユーザーへの通知は、重みが変わったときか、
  予想を大きく外す動画が続いたときだけでよい。
- vidIQ のコスト: 1 日あたり基本 5 クレジット (直近 50 本の取得)。
  古い動画の実績が要る日は +5 クレジット。
  2026-12-23 作業終了時点の残高は 50 クレジット (renewable 10 + add-on 40、
  リセット 2027-01-20)。1 日 5 クレジットなら約 10 日分。
  残高が尽きたら `--videos-json` で手元の JSON を渡す運用に切り替える。

## 今後の改善 (実績がたまったら)

- 24h 実測が 10 本以上たまったら、24h レンジの中心値と幅を締め直す。
- 公開 12 時間時点の実績で 24h 予想を更新する「12h 補正」
  (初速でほぼ決まる: 赤い二重線は 11 時間で 97 回→35 時間で 101 回)。
- 分野・フック型の乗数は、実績ログに分野が記録され始めてから校正する。
