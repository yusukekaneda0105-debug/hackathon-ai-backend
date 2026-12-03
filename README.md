# 学生向けリユースフリマ — Backend

UTTC AIコースの個人開発プロジェクトです。合意済みの設計と作業計画は次を参照してください。

- [Project specification](docs/PROJECT_SPEC.md)
- [商品・機械学習 API 契約](docs/API_CONTRACT.md)
- [Current progress](docs/PROGRESS.md)
- [Work plan](docs/WORK_PLAN.md)
- [Agent handoff prompts](docs/AGENT_HANDOFF.md)

## ローカル起動

1. Docker Desktop を起動し、ターミナルで `hackathon-ai-backend` を開きます。
2. `.env` がまだなければ `cp -n .env.example .env` を実行します。`.env` の MySQL 用パスワード2つをローカル専用の値に置き換えます。出品や購入も確認する場合は、フロントエンドが接続している既存 Firebase プロジェクトの ID を `FIREBASE_PROJECT_ID` に設定します。
3. `docker compose up --build -d` を実行します。MySQL 8.4 が接続を受け付けるようになると、API コンテナが Alembic でテーブルを作成してから起動します。
4. `docker compose ps` で状態を確認し、ブラウザで [API の操作画面](http://localhost:8081/docs) を開きます。起動の詳細は `docker compose logs api` で確認できます。

API のベース URL は `http://localhost:8081` です。Compose はホストの `127.0.0.1:8081` を API コンテナの `8080` に、`127.0.0.1:33307` を MySQL コンテナの `3306` に転送します。API コンテナからは `db:3306` に接続します。停止は `docker compose stop` です。MySQL のデータは Docker のボリュームに残ります。

## CORS の設定

ローカルの Vite を `http://localhost:5173` で開く場合は、バックエンドの `.env` に以下を設定します。ブラウザで開く URL が `http://127.0.0.1:5173` や別ポートの場合は、そのオリジンも明示的に追加してください。

```dotenv
CORS_ORIGINS=http://localhost:5173
```

後で Vercel プレビューから呼ぶ場合は、ブラウザで実際に開くプレビュー URL のオリジン（スキーム、ホスト、必要ならポート）を、バックエンドの `CORS_ORIGINS` に設定します。例のホスト名は実際の URL に置き換えてください。複数指定はカンマ区切りです。パス、末尾のスラッシュ、ワイルドカードは使いません。空の値はクロスオリジンを許可しない設定です。 [Vercel のプレビュー URL](https://vercel.com/docs/deployments/generated-urls)

```dotenv
CORS_ORIGINS=https://example-branch-preview.vercel.app,https://example-marketplace.vercel.app
```

ローカルで設定を変えたら `docker compose up -d api` で反映します。フロントエンドが呼ぶ API のベース URL は、ローカルでは `http://localhost:8081`、プレビューからは公開後の Cloud Run の HTTPS URL です。許可するメソッドは `GET` と `POST` です。ブラウザが事前に送る `OPTIONS` は FastAPI が処理し、`Authorization` と `Content-Type` を許可します。

```sh
curl -i -X OPTIONS http://localhost:8081/api/v1/products \
  -H 'Origin: http://localhost:5173' \
  -H 'Access-Control-Request-Method: POST' \
  -H 'Access-Control-Request-Headers: authorization,content-type'
```

許可済みのオリジンでは `200` と、そのオリジンを値に持つ `Access-Control-Allow-Origin` が返ります。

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

## Cloud Run / Cloud SQL の準備

対象は UTTC 管理のプロジェクトです。Cloud Run のコンテナは Dockerfile の既定コマンドで起動します。Cloud Run が渡す `PORT` を使い、未指定なら `8080` で待ち受けます。 [Cloud Run のコンテナ要件](https://docs.cloud.google.com/run/docs/container-contract)

```sh
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8080}"
```

以下は Cloud Run の組み込み Cloud SQL 接続を使う場合の設定です。接続先インスタンスを Cloud Run 側に関連付けると、インスタンス接続名に対応するソケットが使えます。既存インスタンスの IP 構成・証明書モードに応じて、UTTC 管理者が接続方法と実行環境を確定してください。 [Cloud Run から Cloud SQL MySQL への接続](https://docs.cloud.google.com/sql/docs/mysql/connect-run)

| 環境変数 | 設定する内容 |
| --- | --- |
| `PORT` | Cloud Run が注入する HTTP ポート。通常は `8080` |
| `MYSQL_UNIX_SOCKET` | `/cloudsql/PROJECT_ID:REGION:INSTANCE_NAME`。指定時は下記の TCP 設定を使わない |
| `MYSQL_HOST` / `MYSQL_PORT` | TCP 接続方式を採用する場合のみ接続先を指定。Compose は `db` / `3306` を設定 |
| `MYSQL_DATABASE` | 利用を承認された MySQL データベース名 |
| `MYSQL_USER` | アプリ用の MySQL ユーザー名 |
| `MYSQL_PASSWORD` | Secret Manager のシークレットを環境変数に割り当てる |
| `FIREBASE_PROJECT_ID` | フロントエンドの Firebase Authentication と同じプロジェクト ID |
| `CORS_ORIGINS` | 許可する Vercel などのブラウザオリジン |

`MYSQL_ROOT_PASSWORD` は Compose がローカルの MySQL を初期化するための値です。本番 API にはアプリ用ユーザーの認証情報を渡します。 [Cloud Run のシークレット設定](https://docs.cloud.google.com/run/docs/configuring/services/secrets)

### GCP 側で残る作業

1. UTTC が管理するプロジェクト、既存の Cloud Run / Cloud SQL の利用可否、担当者、課金の負担先を確認します。
2. Cloud SQL Admin API の有効化状況を確認し、選んだ接続方式を Cloud Run に設定します。実行サービスアカウントには `roles/cloudsql.client` と、利用するシークレットの読み取り権限が必要です。MySQL 側でアプリ用の DB と権限を確認します。 [Cloud SQL の接続設定](https://docs.cloud.google.com/sql/docs/mysql/connect-run) · [シークレットの権限](https://docs.cloud.google.com/run/docs/configuring/services/secrets)
3. 承認された接続先で、権限を持つ担当者が API 公開前に `alembic upgrade head` を一度適用します。ローカル Compose は起動時に適用し、Cloud Run 用イメージの既定コマンドは Uvicorn の起動だけを担当します。
4. ブラウザから直接アクセスできる Cloud Run の公開設定か、承認済みの中継方式かを決めます。設定後、公開 URL の `/health` に加え、DB を使う商品一覧と、実際の Firebase ID トークンを使う操作を確認します。Firebase の公開鍵取得には Google への HTTPS 接続が必要です。

費用が発生しうる項目は、Cloud Run のリクエスト・CPU・メモリ・ネットワーク使用量、Cloud SQL のインスタンス・ストレージ・バックアップ、必要に応じたイメージのビルドと保管、シークレット管理です。料金や無料枠は UTTC 管理者が構成に合わせて確認します。 [Cloud Run](https://cloud.google.com/run/pricing) · [Cloud SQL](https://cloud.google.com/sql/pricing) · [Cloud Build](https://cloud.google.com/build/pricing) · [Artifact Registry](https://cloud.google.com/artifact-registry/pricing) · [Secret Manager](https://cloud.google.com/secret-manager/pricing)
