# 学生向けリユースフリマ — Backend

UTTC AIコースの個人開発プロジェクトです。合意済みの設計と作業計画は次を参照してください。

- [Project specification](docs/PROJECT_SPEC.md)
- [Current progress](docs/PROGRESS.md)
- [Work plan](docs/WORK_PLAN.md)
- [Agent handoff prompts](docs/AGENT_HANDOFF.md)

## ローカル起動

1. Docker Desktop を起動し、ターミナルで `hackathon-ai-backend` を開きます。
2. `.env` がまだなければ `cp -n .env.example .env` を実行します。`.env` の MySQL 用パスワード2つをローカル専用の値に置き換えます。出品や購入も確認する場合は、フロントエンドが接続している既存 Firebase プロジェクトの ID を `FIREBASE_PROJECT_ID` に設定します。
3. `docker compose up --build -d` を実行します。MySQL 8.4 が接続を受け付けるようになると、API コンテナが Alembic でテーブルを作成してから起動します。
4. `docker compose ps` で状態を確認し、ブラウザで [API の操作画面](http://localhost:8081/docs) を開きます。起動の詳細は `docker compose logs api` で確認できます。

API は `localhost:8081`、MySQL は `127.0.0.1:33307` から利用できます。停止は `docker compose stop` です。MySQL のデータは Docker のボリュームに残ります。

## 動作確認

```sh
curl -i http://localhost:8081/health
curl -i http://localhost:8081/api/v1/products
curl -i http://localhost:8081/api/v1/products/2147483647
curl -i -X POST http://localhost:8081/api/v1/products/1/purchase
docker compose exec api alembic current
```

初回起動時は順に `200` と `{"status":"ok"}`、`200` と空の一覧 `[]`、`404`、`401`、マイグレーション `0001_marketplace (head)` が期待されます。初期商品は投入されません。

出品と購入は、既存の Firebase Authentication にログインした架空のデモアカウント2つで確認します。API の操作画面の **Authorize** に、フロントエンドでログインしたアカウントから取得した Firebase ID トークン（Firebase SDK の `getIdToken()` の戻り値）を貼り付けます。値の先頭に `Bearer` を付ける必要はありません。

1. 出品者のトークンで `POST /api/v1/products` を開き、**Try it out** から次の JSON を送ります。応答は `201` です。返された `id` を控えます。

   ```json
   {
     "title": "はじめての統計学",
     "description": "架空のデモ商品です。書き込みはありません。",
     "category": "教科書",
     "condition": "good",
     "price_yen": 1500
   }
   ```

2. 同じトークンで `POST /api/v1/products/{product_id}/purchase` に控えた ID を入れ、本文を空にするか `{}` を送ります。自己購入は `403` になります。
3. **Authorize** で購入者のトークンに切り替え、同じ商品を購入します。初回は `201`、再度実行すると `409` です。`GET /api/v1/products/{product_id}` で `status` が `sold` になっていることを確認できます。

トークンと `.env` は Git や共有ログに載せないでください。サーバーの検証に必要なのは Firebase プロジェクト ID と Google の公開鍵への HTTPS 接続です。有効期限内のトークンについて、Firebase 上での個別の失効やアカウント無効化は照会していません。

## 機械学習

### データ

[reference_products.csv](app/ml/reference_products.csv) はこのプロジェクト用に手作業で作成した架空データです。教科書・参考書、電卓・文具、PC 周辺機器、実験・製図用品の4カテゴリに各5商品あり、各商品に3段階の状態と想定価格を設定しました。20商品・60件のうち、学習用は16商品・48件、評価用は4商品・12件です。同じ商品の別状態が学習用と評価用にまたがらないよう、商品単位で分けています。外部データのダウンロードや外部サービスのキーは不要です。価格は手入力の想定値なので、評価結果が示すのはこの架空データ上の傾向です。

### 教師あり学習 — 中古価格の目安

商品名を2〜3文字の並びに分け、TF-IDF で数値化します。カテゴリ・ブランド・状態は、それぞれの値を表す0/1の列に変換します。この入力から Ridge 回帰で想定価格（円）を学習します。希望価格は入力に含めません。[Ridge 回帰の資料](https://scikit-learn.org/1.8/modules/generated/sklearn.linear_model.Ridge.html)

評価用の12件で MAE（平均で何円のずれが出るか）と RMSE（大きなずれを重く見る指標）を計算します。学習データのカテゴリ・状態別中央値を返す方法とも比較します。表示する価格帯は、学習用16商品を商品単位で4分割して順に検証したときの絶対誤差の90パーセンタイルを、予測値の上下に足し引きしています。価格帯は参考値です。

### 教師なし学習 — 類似商品のグループ

商品名・カテゴリ・ブランド・状態に価格を加え、K-means で4グループに分けます。価格は `log(1 + 価格)` にしてから、平均0・標準偏差1にそろえます。価格とカテゴリは入力特徴量として使い、クラスタの正解ラベルは与えません。クラスタ数はデモ用に4に固定しました。学習用と評価用それぞれで、グループのまとまりを表すシルエット係数と、グループごとの件数を確認します。この係数は、ユーザーが推薦を有用と感じるかを測るものではありません。[K-means の資料](https://scikit-learn.org/1.8/modules/generated/sklearn.cluster.KMeans.html)

実際の推薦では、販売中の新しい出品200件までを候補として、同じグループの商品を特徴量の距離が近い順に返します。同じグループに候補がいない場合や未知のカテゴリでは、同じカテゴリで価格が近い商品を返します。候補がなければ空の配列を返します。

### 評価の再現と API の確認

Docker 上の scikit-learn 1.8.0 での実測結果です。

| 確認項目 | 結果 |
| --- | --- |
| 価格予測の MAE / RMSE（評価12件） | 445.8円 / 499.6円 |
| カテゴリ・状態別中央値の MAE（同じ評価12件） | 290.0円 |
| 価格帯の幅と、評価価格が価格帯に入った件数 | 予測値の上下1,550円、12件中12件 |
| クラスタリングのシルエット係数 | 学習48件で0.202、評価12件で0.193 |
| クラスタごとの件数（クラスタID 0〜3 の順） | 学習10・14・12・12件、評価3・3・3・3件 |

今回の架空データでは、カテゴリ・状態別中央値のほうが平均誤差は小さくなりました。価格帯に12件すべてが入った結果も、今後の出品に対する保証にはなりません。実際の中古価格の予測精度や推薦の有用性は、実データでの確認が必要です。

```sh
docker compose up --build -d
docker compose exec api python -m app.ml.evaluate
curl -sS http://localhost:8081/api/v1/ml/price-estimate \
  -H 'Content-Type: application/json' \
  -d '{"title":"統計学入門","category":"教科書","condition":"good"}'
curl -sS 'http://localhost:8081/api/v1/ml/similar-products?product_id=1'
```

- 価格目安は `estimated_price_yen`、`range_low_yen`、`range_high_yen`、`model_version`、`category_seen` を返します。価格は整数の円です。学習データにないカテゴリは `category_seen: false` で識別できます。
- 類似商品は `product_id`、`method`、`model_version`、`items` を返します。`method` は `cluster`（学習済みグループ）、`category_fallback`（同じカテゴリで価格が近い順）、`none`（候補なし）です。例の `1` は登録した商品の ID に置き換えます。存在しない商品は `404` です。

両モデルは同梱 CSV から各 API プロセスの初回利用時に学習し、以降はメモリ上で再利用します。評価コマンドも同じ学習処理を使います。CSV は評価と学習のためにあり、起動時に商品 DB へ投入されません。Gemini 連携は Vertex AI の利用設定が整うまで保留します。

## デプロイ

本番の想定は UTTC 管理の Cloud Run と Cloud SQL（MySQL）です。`compose.yaml` はローカル用です。本番でマイグレーションを適用する手順は、既存の Cloud SQL への接続方法が決まった時点で整備します。
