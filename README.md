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

## デプロイ

本番の想定は UTTC 管理の Cloud Run と Cloud SQL（MySQL）です。`compose.yaml` はローカル用です。本番でマイグレーションを適用する手順は、既存の Cloud SQL への接続方法が決まった時点で整備します。
