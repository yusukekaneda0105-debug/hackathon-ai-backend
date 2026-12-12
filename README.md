# 学生向けリユースフリマ — Backend

UTTC AIコースの個人開発プロジェクトです。合意済みの設計と作業計画は次を参照してください。

- [Project specification](docs/PROJECT_SPEC.md)
- [商品・機械学習 API 契約](docs/API_CONTRACT.md)
- [Current progress](docs/PROGRESS.md)
- [Work plan](docs/WORK_PLAN.md)
- [Gemini / Vertex AI setup](docs/GEMINI_SETUP.md)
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

ローカルで設定を変えたら `docker compose up -d api` で反映します。フロントエンドが呼ぶ API のベース URL は、ローカルでは `http://localhost:8081`、プレビューからは公開後の Cloud Run の HTTPS URL です。`GET`、`POST`、`PATCH`、`PUT`、`DELETE` を許可します。ブラウザが事前に送る `OPTIONS` は FastAPI が処理し、`Authorization` と `Content-Type` を許可します。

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
curl -i http://localhost:8081/api/v1/universities
curl -i 'http://localhost:8081/api/v1/me/purchase-requests?role=buyer'
docker compose exec api alembic current
```

初回起動時は順に `200` と `{"status":"ok"}`、未認証の `401`、大学一覧の `200`、未認証の `401`、マイグレーション `0008_university_trades (head)` が期待されます。初期商品は投入されません。スキル依頼・商品編集・お気に入りは [API 契約書](docs/API_CONTRACT.md#スキル商品編集お気に入り) から確認できます。

出品と購入は、既存の Firebase Authentication にログインした架空のデモアカウント2つで確認します。API の操作画面の **Authorize** に、フロントエンドでログインしたアカウントから取得した Firebase ID トークン（Firebase SDK の `getIdToken()` の戻り値）を貼り付けます。値の先頭に `Bearer` を付ける必要はありません。

両者は先に `PUT /api/v1/me/university` で同じ大学を選びます。指定の開発者だけは大学選択を免除できます。使う場合はサーバー側の `DEVELOPER_EMAILS` に指定された2アカウントだけを設定します。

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

2. **Authorize** で購入者のトークンに切り替え、`POST /api/v1/products/{product_id}/purchase-requests` に `{"requested_methods":["campus_meetup"]}` を送ります。応答は `201` と依頼 ID です。
3. 出品者のトークンに戻し、`PATCH /api/v1/purchase-requests/{request_id}` に `{"action":"approve","selected_method":"campus_meetup"}` を送ります。応答は `200` で、取引は待ち合わせの合意待ちになります。
4. 両者が同じ地点・日時枠を選び、購入者が模擬決済します。待ち合わせ時刻以降に購入者が受取確認すると、取引が完了し、商品が `sold` になります。

配送の見積と確定送料に差を付けるには、ローカル `.env` の `MOCK_SHIPPING_RATES_JSON` を `'{"confirmation_adjustment_yen":75}'` に設定し、API を再起動します。画像や住所は架空のデモデータを使います。受け取り方法、手数料、模擬配送の進め方は [API 契約書](docs/API_CONTRACT.md#モノの模擬購入依頼) を参照してください。

トークンと `.env` は Git や共有ログに載せないでください。サーバーの検証に必要なのは Firebase プロジェクト ID と Google の公開鍵への HTTPS 接続です。有効期限内のトークンについて、Firebase 上での個別の失効やアカウント無効化は照会していません。

### 購入依頼の自動テスト

このテストはテスト用の取引を DB に作成します。検証用のローカル Compose をプロジェクト名 `recampus-test` で起動した場合の実行例です。

```sh
docker compose -p recampus-test exec -T api mkdir -p /app/tests
docker compose -p recampus-test cp tests/test_purchase_requests.py api:/app/tests/test_purchase_requests.py
docker compose -p recampus-test exec api python -m unittest discover -s tests -v
```

## 機械学習

### データと前処理

[reference_products.csv](app/ml/reference_products.csv) はこのプロジェクト用に手作業で作成した架空データです。教科書・参考書、電卓・文具、PC 周辺機器、実験・製図用品の4カテゴリに各5商品があり、各商品を3段階の状態と想定価格に展開しています。商品単位で学習用16商品・48件と、前回と同じ評価用4商品・12件に分離しました。価格ラベルは想定値で、実取引から収集した価格は0件です。

カリキュラムで挙がった公開データも検討しました。Amazon Reviews 2023 はメタデータのサンプルを閲覧できますが、米ドル建ての掲載価格で、日本円の中古価格や本アプリの状態区分は得られません。MerRec は価格と状態の列がありますが、米国向けのデータで公開全体は大規模です。Kaggle の eCommerce behavior data はストアでの行動履歴で、今回必要な日本の中古価格・商品の状態と対応する小さなサンプルは確認できませんでした。いずれも学習・評価には使っていません。 [Amazon Reviews 2023](https://amazon-reviews-2023.github.io/) · [MerRec](https://huggingface.co/datasets/mercari-us/merrec) · [Kaggle eCommerce behavior data](https://www.kaggle.com/datasets/mkechinov/ecommerce-behavior-data-from-multi-category-store)

商品名、カテゴリ、ブランドは Unicode の表記、英字の大文字・小文字、余分な空白をそろえます。`教科書` と `参考書` のような一部のカテゴリ表記は同じ値にまとめます。商品名を2〜3文字の並びに分けて TF-IDF にし、カテゴリ・ブランド・状態は値ごとの0/1の列に変換します。

### 教師あり学習 — 中古価格の目安

旧 Ridge 回帰（円をそのまま学習）、対数 Ridge 回帰（`log(1+価格)` を学習し円に戻す）、カテゴリ・状態別の中央値を比較しました。未知の組み合わせの中央値は学習データ全体の中央値です。両回帰の特徴量は同じで、希望価格は入力に含めません。学習用16商品を `GroupKFold` で4分割し、各モデルと中央値に同じ分割を適用します。特徴量の変換も各分割の学習側だけで合わせます。回帰モデルは学習側の交差検証 MAE で選び、全48件で再学習します。評価用12件は、前回との比較用に同じ分割を再利用しています。 [Ridge 回帰](https://scikit-learn.org/1.8/modules/generated/sklearn.linear_model.Ridge.html)

| 方法 | 学習側の交差検証 MAE | 評価 MAE（12件） | 評価 RMSE（12件） |
| --- | ---: | ---: | ---: |
| 旧 Ridge | 794.3円 | 445.8円 | 499.6円 |
| 対数 Ridge（採用） | 748.0円 | 372.6円 | 489.3円 |
| カテゴリ・状態別中央値 | 952.1円 | 290.0円 | 456.9円 |

対数 Ridge は架空データの今回の分割で旧 Ridge より誤差が小さくなりました。評価用12件では中央値が最良です。学習側の交差検証で選んだモデルが、評価側でも中央値を超える結果にはなりませんでした。価格帯は交差検証での絶対誤差の90パーセンタイルを予測値の上下に足し引きします。今回の幅は片側1,515円で、12件が価格帯に入りました。小さな架空データを使った結果なので、実取引への精度や価格帯の保証はできません。

### 教師なし学習 — 類似商品のグループ

商品名・カテゴリ・ブランド・状態に、`log(1+価格)` を平均0・標準偏差1にそろえた特徴量を加えます。旧版は全特徴を重み1で使います。新版は商品名とカテゴリを1.0、ブランドと状態を0.4、価格を0.5にし、価格差や同一ブランドだけで類似度が決まる影響を抑えます。K-means の学習に正解クラスタは与えません。新版は `k=3,4,5` を学習データで比較し、最良の学習シルエット係数との差が0.01以内で最小の `k` を選びます。 [K-means](https://scikit-learn.org/1.8/modules/generated/sklearn.cluster.KMeans.html)

| 特徴量とクラスタ数 | 学習シルエット | 評価シルエット | 評価で使われたクラスタの件数 |
| --- | ---: | ---: | --- |
| 旧・4 | 0.202 | 0.193 | 3・3・3・3 |
| 新・3 | 0.238 | 0.446 | 3・3・6 |
| 新・4（採用） | 0.319 | 0.637 | 3・3・3・3 |
| 新・5 | 0.325 | 0.637 | 3・3・3・3（1グループは割当なし） |

シルエット係数は、それぞれの特徴空間でクラスタがどの程度離れているかを表します。新版はカテゴリを相対的に重く扱い、評価例も4カテゴリ各1商品なので、数値の差から推薦の有用性は判断できません。

評価用の各商品（状態 `good`）を、学習用の状態 `good` の16商品に照合した例です。明らかに関連する候補と、カテゴリが同じでも目的が異なる候補の両方が見つかりました。最上位のカテゴリ一致は旧版と新版ともに4件中4件です。

| 評価対象（架空） | 新版の最上位候補 | 解釈 |
| --- | --- | --- |
| 統計モード付き関数電卓 | 関数電卓 | 関数電卓同士 |
| USB-C HDMI 変換アダプター | USB-C 7ポートハブ | 接続方式は近い。HDMI 対応は商品仕様の確認が必要 |
| 統計学入門 | プログラミング入門 Python | 教科書カテゴリは一致。学ぶ内容は異なる |

実際の API では、販売中の新しい出品200件までから、同じグループで特徴量の距離が近い商品を返します。同じグループに候補がいない場合や未知のカテゴリでは、同じカテゴリで価格が近い商品を返します。候補がなければ空の配列です。実際の中古価格の精度とユーザーにとっての推薦の有用性は未確認です。

### 次の閲覧商品を予測するGRUのオフライン実験

[MerRecの公開プレビュー](https://huggingface.co/datasets/mercari-us/merrec/viewer/default/train) の先頭1,000行から、`c0_name=Women` と `event_id=item_view` の行だけを使いました。該当は680閲覧・79セッションです。`session_id` 内を `stime` 順（同時刻はプレビュー行番号順）に並べ、次の閲覧の `item_id` を予測しました。2023年5月29日を境に、終了が境界前のセッションを学習、開始が境界以後のセッションを評価に使い、境界をまたぐセッションは除外する方式です。実験では複数閲覧の39セッションをGRUの学習に、18セッションを評価に使いました。

学習側に現れた475商品を両方式の候補集合とし、評価側の151件の次閲覧を数えました。候補に存在した正解は5件です。未知の正解も分母に入れた **HitRate@10 は GRU・学習データの人気順ともに1/151件（0.66%）** でした。基準を上回らず、公開プレビューの規模と候補の重なりも小さいため、推薦改善の根拠にはしていません。Re:Campusの実データとの対応は未確認です。既存の教師なし学習であるK-means推薦は維持しています。

実験は Python 3.14 / PyTorch 2.15.0（CPU）で実行しました。再現する場合はPyTorchをアプリとは別の実験環境に導入し、公開プレビューを一時フォルダに取得します。公開プレビューの並びが変われば結果も変わります。

```sh
sample_dir=$(mktemp -d)
for offset in 0 100 200 300 400 500 600 700 800 900; do
  curl -fsS --max-time 15 --max-filesize 2000000 \
    "https://datasets-server.huggingface.co/rows?dataset=mercari-us%2Fmerrec&config=default&split=train&offset=${offset}&length=100" \
    -o "$sample_dir/merrec-rows-$offset.json" || break
done
python experiments/merrec_gru.py "$sample_dir"/merrec-rows-*.json
```

データの条件は [MerRecのデータセットカード](https://huggingface.co/datasets/mercari-us/merrec) の CC BY-NC 4.0 を参照してください。データと学習済みモデルはリポジトリやアプリに含めていません。再配布・モデル公開・実サービス利用の前に適用条件を確認します。

価格提案には今回変更を加えていません。MerRecの `price` は成約価格として検証できておらず、日本円の成約価格と商品状態を結び付けた評価用データが不足しています。

### 再現と API 確認

上記は Docker 上の scikit-learn 1.8.0 で計測した結果です。

```sh
docker compose up --build -d
docker compose exec api python -m app.ml.evaluate
curl -sS http://localhost:8081/api/v1/ml/price-estimate \
  -H 'Content-Type: application/json' \
  -d '{"title":"統計学入門","category":"教科書","condition":"good"}'
curl -sS -H "Authorization: Bearer ${FIREBASE_ID_TOKEN}" \
  'http://localhost:8081/api/v1/ml/similar-products?product_id=1'
```

類似商品の例の `1` は登録済みの商品 ID に置き換えます。両モデルは同梱 CSV から各 API プロセスの初回利用時に学習し、メモリ上で再利用します。CSV は DB に自動投入されません。API の応答は [API 契約書](docs/API_CONTRACT.md) に記載しています。Gemini の商品説明生成 API は Vertex AI 経由で利用します。Cloud Run の設定は [Gemini / Vertex AI 設定手順](docs/GEMINI_SETUP.md) を参照してください。

行動履歴を使うバスケット分析・次の商品推薦に必要なデータと試行案は [行動履歴を使う推薦の検討](docs/BEHAVIOR_RECOMMENDATION.md) に記載しています。

## Cloud Run / Cloud SQL の準備

[Cloud Run・Cloud SQL 設定手順](docs/CLOUD_RUN_SETUP.md) に、既存の `marketplace` の接続値、アクセス範囲を分けた MySQL ユーザー、Secret Manager、Alembic Job、Cloud Run サービス、Vercel Preview の手順をまとめています。ローカル Compose は起動時にマイグレーションを行い、Cloud Run サービスは Dockerfile の既定で `0.0.0.0:${PORT:-8080}` に API を起動します。GCP 上のマイグレーションはサービス公開前に専用 Job で実行します。
