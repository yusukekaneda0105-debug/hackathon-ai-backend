# 商品・機械学習 API 契約

この文書は商品 API（PR #2）と機械学習 API（PR #3）の実装に対応します。ローカル Compose のベース URL は `http://localhost:8081` です。対話形式で試す場合は [Swagger UI](http://localhost:8081/docs)、型定義を確認する場合は [OpenAPI JSON](http://localhost:8081/openapi.json) を開きます。Cloud Run で公開した後は、そのサービスの HTTPS URL をベース URL に設定します。

## リクエストの共通ルール

- JSON を送るときは `Content-Type: application/json` を付けます。出品・購入では、ログインしたユーザーの Firebase SDK の `getIdToken()` で得た ID トークンを `Authorization: Bearer <Firebase ID token>` に設定します。
- 商品 ID・価格は整数です。日時は UTC の ISO 8601 文字列で、例では末尾に `Z` が付きます。価格の単位は円です。
- ブラウザから別オリジンで呼ぶ場合は、フロントエンドのオリジンをバックエンドの `CORS_ORIGINS` に登録します。CORS と Firebase 認証の設定は [README](../README.md#cors-の設定) を参照してください。

| メソッドとパス | Firebase 認証 | 成功時 |
| --- | --- | --- |
| `GET /api/v1/products` | 不要 | `200`、商品オブジェクトの配列 |
| `GET /api/v1/products/{product_id}` | 不要 | `200`、商品オブジェクト |
| `POST /api/v1/products` | 必須 | `201`、作成された商品オブジェクト |
| `POST /api/v1/products/{product_id}/purchase` | 必須 | `201`、購入記録 |
| `POST /api/v1/ml/price-estimate` | 不要 | `200`、参考価格と価格帯 |
| `GET /api/v1/ml/similar-products?product_id=...` | 不要 | `200`、推薦方法と商品オブジェクトの配列 |
| `POST /api/v1/ai/generate-description` | 必須 | `200`、Gemini が生成した説明文の下書き |

## スキル・商品編集・お気に入り

| メソッドとパス | Firebase 認証 | 成功時 |
| --- | --- | --- |
| `GET /api/v1/skills` | 不要 | `200`、スキル配列 |
| `GET /api/v1/skills/{id}` | 不要 | `200`、スキル |
| `POST /api/v1/skills` | 必須 | `201`、作成したスキル |
| `POST /api/v1/skills/{id}/requests` | 必須 | `201`、作成した依頼 |
| `GET /api/v1/me/skill-requests?role=buyer\|seller` | 必須 | `200`、自分が当事者の依頼配列 |
| `PATCH /api/v1/skill-requests/{id}` | 必須 | `200`、更新後の依頼 |
| `PATCH /api/v1/products/{id}` | 必須 | `200`、更新後の商品 |
| `GET /api/v1/me/favorites` | 必須 | `200`、お気に入りの商品オブジェクト配列 |
| `PUT /api/v1/products/{id}/favorite` | 必須 | `204`、本文なし |
| `DELETE /api/v1/products/{id}/favorite` | 必須 | `204`、本文なし |

配列の API は `limit`（1〜100、既定50）と `offset`（0〜2,147,483,647、既定0）を受け付け、該当なしは `[]` を返します。スキルと依頼は ID 降順、お気に入りは登録日時降順・同時刻なら商品 ID 降順です。`{id}` は 1〜2,147,483,647 の整数です。

### スキル出品と依頼

```json
{
  "title": "Python の基礎を一緒に学ぶ",
  "description": "初めての方向けに変数と条件分岐を練習します。",
  "category": "プログラミング",
  "price_type": "hourly",
  "price_yen": 1500,
  "delivery_mode": "both"
}
```

- `title`、`description`、`category` の上限は 120、4,000、60 文字です。空文字は不可。`price_type` は `fixed`（固定）、`hourly`（時間単価）、`quote`（見積もり）。`price_yen` は正の JSON 整数（最大 2,147,483,647）で、`quote` のときだけ省略または `null` にできます。
- `delivery_mode` は `online`（オンライン）、`on_campus`（学内対面の希望）、`both`（両方）です。提供方法の指定で閲覧者の所属は制限されません。
- 任意の `duration_minutes` は正の JSON 整数（最大 2,147,483,647）または `null` です。スキルの応答には入力項目に加え `id`、`seller_uid`、`status: "active"`、`created_at`、`updated_at` が含まれます。出品者 UID はトークンから取得します。
- 依頼の本文は `{"message":"初めてですが受講できますか？"}` です。1〜2,000文字のメッセージが必須で、依頼者 UID はトークンから取得します。自分のスキルへの依頼は `403` です。応答と履歴には `id`、`skill_id`、`seller_uid`、`requester_uid`、`message`、`status`、`created_at`、`updated_at`、`skill`（`id`、`title`、`price_type`、`price_yen`）が含まれます。作成時は `requested` です。決済やスキルの価格予測はありません。
- 状態更新の本文は `{"status":"accepted"}` の形式です。出品者は `requested → accepted / declined`、`accepted → completed` が可能で、依頼者は `requested / accepted → cancelled` が可能です。状態の再設定や終端状態からの更新は `409`、当事者の役割にない操作は `403`、依頼が存在しない場合や当事者以外からの更新は `404` です。

### 商品編集とお気に入り

- 商品編集は `{"price_yen":1800}` のように変更する項目だけ送ります。編集可能なのは出品リクエストと同じ項目です。省略された項目は維持し、`brand` と `image_url` は `null` で消せます。空の本文や `seller_uid`、`status` などの未定義項目は `422`、対象商品がなければ `404` です。出品者本人以外は商品の状態にかかわらず `403` です。出品者本人は販売中の商品を編集でき、売り切れ商品の編集は `409 Conflict`（`{"detail":"Product is already sold"}`）を返します。購入記録には購入時点の価格が残ります。
- お気に入りの `PUT` と `DELETE` は本文不要です。繰り返しても重複せず `204` を返します。対象商品が存在しない場合は `PUT` が `404`、`DELETE` は解除済みとして `204` です。一覧はトークンの UID で絞り込み、売却済みの商品も含みます。

## 商品一覧・詳細

`GET /api/v1/products?limit=20&offset=0` は、商品を新しい順（ID 降順）に返します。本文は不要です。クエリの `limit` は整数 1〜100（既定50）、`offset` は整数 0〜2,147,483,647（既定0）です。売り切れも `status: "sold"` で返ります。該当なしは `200` と `[]` です。応答は配列そのもので、総件数は含みません。

`GET /api/v1/products/42` は ID が42の商品を返します。パスの `product_id` は整数 1〜2,147,483,647 です。本文は不要です。対象が存在しなければ `404`、ID の形式や範囲が不正なら `422` です。一覧のクエリが範囲外の場合も `422` です。

以下は商品オブジェクトの例で、一覧の各要素、詳細、出品成功時、推薦の `items` で同じ形式を使います。`brand` と `image_url` は文字列または `null` です。`status` は `available` または `sold` です。

```json
{
  "id": 42,
  "seller_uid": "example-seller",
  "title": "統計学入門",
  "description": "書き込みはありません。",
  "category": "教科書",
  "brand": null,
  "condition": "good",
  "price_yen": 1500,
  "image_url": null,
  "status": "available",
  "created_at": "2026-12-04T00:00:00Z",
  "updated_at": "2026-12-04T00:00:00Z"
}
```

## 出品

`POST /api/v1/products` に Firebase ID トークンを付けて次の JSON を送ります。

```json
{
  "title": "統計学入門",
  "description": "書き込みはありません。",
  "category": "教科書",
  "condition": "good",
  "price_yen": 1500
}
```

| キー | 条件 |
| --- | --- |
| `title` | 必須。1〜120文字 |
| `description` | 必須。1〜4,000文字 |
| `category` | 必須。1〜60文字 |
| `condition` | 必須。`like_new`、`good`、`fair` のいずれか |
| `price_yen` | 必須。1〜2,147,483,647 の JSON 整数。例では `1500` |
| `brand` | 任意。80文字以下の文字列または `null` |
| `image_url` | 任意。HTTP(S) URL（2,083文字以下）または `null` |

商品名、説明、カテゴリ、ブランドは前後の空白を取り除きます。成功時は `201` と上記の商品オブジェクトを返します。サーバーが `id` と日時を設定し、`seller_uid` はトークンから取得します。新規商品の `status` は `available` です。トークンの欠落・無効は `401`、`seller_uid` など未定義のキーや必須項目・値の不備は `422`、認証や DB の設定不足は `503` です。

## 模擬購入

`POST /api/v1/products/42/purchase` に Firebase ID トークンを付けます。`product_id` は整数 1〜2,147,483,647 です。本文は省略するか `{}` を送ります。JSON の `null` も受け付けます。`buyer_uid` などのキーを送ると `422` です。サーバーは購入者をトークンから特定し、購入記録の作成と売り切れへの更新を同じトランザクションで実行します。決済処理はありません。

成功時の `201` の例です。`id` は購入記録の ID で、`price_yen` は購入時点の価格です。

```json
{
  "id": 7,
  "product_id": 42,
  "buyer_uid": "example-buyer",
  "price_yen": 1500,
  "purchased_at": "2026-12-04T01:00:00Z"
}
```

トークンの欠落・無効は `401`、自己購入は `403`、存在しない商品は `404`、売り切れは `409`、不正な ID や本文は `422`、認証や DB の設定不足は `503` です。自己購入と売り切れの両方に該当する場合は `403` が優先されます。

## 価格予測

`POST /api/v1/ml/price-estimate` に、出品時と同じ制約の `title`、`category`、`condition`、任意の `brand` を送ります。本文に `price_yen` や `description` などを含めた場合は `422` です。入力不備も `422`、同梱の学習データが見つからない場合は `503` です。

```json
{
  "title": "統計学入門",
  "category": "教科書",
  "condition": "good"
}
```

`200` の応答例です。学習したカテゴリであれば `category_seen` は `true` です。未知のカテゴリでも予測を返し、`category_seen` は `false` になります。価格帯は参考値です。

```json
{
  "estimated_price_yen": 1740,
  "range_low_yen": 225,
  "range_high_yen": 3255,
  "model_version": "log-ridge-reference-v2",
  "category_seen": true
}
```

## 類似商品推薦

`GET /api/v1/ml/similar-products?product_id=42&limit=6` に本文は不要です。クエリの `product_id` は必須の整数 1〜2,147,483,647、`limit` は整数 1〜20（既定6）です。対象がなければ `404`、クエリが不正なら `422` です。DB の設定不足は `503` です。

対象商品を除いた販売中の新しい出品200件までから候補を選びます。`items` は商品オブジェクトの配列で、候補がなければ空配列です。

| `method` | 並び順と `model_version` |
| --- | --- |
| `cluster` | 同じクラスタの商品を特徴量の距離が近い順に返す。現行版は `kmeans-weighted-reference-v2` |
| `category_fallback` | 同じカテゴリの商品を価格が近い順に返す。`model_version` は `null` |
| `none` | 候補なし。`items` は `[]`、`model_version` は `null` |

候補なしの場合の `200` の例です。

```json
{
  "product_id": 42,
  "method": "none",
  "model_version": null,
  "items": []
}
```

## Geminiによる商品説明の下書き

`POST /api/v1/ai/generate-description` はFirebase IDトークンが必要です。出品フォームで入力した商品名、カテゴリ、状態、任意のブランドとメモをVertex AI経由でGeminiに渡し、商品説明の下書きを返します。下書きは画面上で編集してから出品します。生成した説明文は自動で保存・出品されません。

リクエスト例：

```json
{
  "title": "統計力学の教科書",
  "category": "教科書・参考書",
  "condition": "good",
  "brand": null,
  "notes": "書き込みが数ページあります"
}
```

| キー | 条件 |
| --- | --- |
| `title` | 必須。1〜120文字 |
| `category` | 必須。1〜60文字 |
| `condition` | 必須。`like_new`、`good`、`fair` のいずれか |
| `brand` | 任意。80文字以下または `null` |
| `notes` | 任意。1,000文字以下または `null` |

成功時は `200` と次の JSON を返します。`model` は使用したモデル名です。

```json
{
  "description": "統計力学を学ぶ方向けの教科書です。書き込みが数ページあります。",
  "model": "gemini-3.5-flash-lite"
}
```

Vertex AI API、Geminiの呼び出し権限、Cloud Run環境変数が未設定の場合やモデル呼び出しに失敗した場合は `503` を返します。設定は [Gemini / Vertex AI 設定手順](GEMINI_SETUP.md) を参照してください。

## エラーの形式

以下の例のほか、サーバーやネットワークの障害では JSON が返らない場合があります。フロントエンドでは HTTP ステータスを見て、`detail` は文字列と配列の両方を扱ってください。

| ステータス | `detail` の文字列の例 |
| --- | --- |
| `401` | `Firebase ID token required` または `Invalid or expired Firebase ID token`。ヘッダーに `WWW-Authenticate: Bearer` が付く |
| `403` | `You cannot purchase your own product` |
| `404` | `Product not found` |
| `409` | `Product is already sold` |
| `503` | `FIREBASE_PROJECT_ID is missing`、`Firebase public keys are temporarily unavailable`、`Database configuration is missing or invalid`、`Price model training data is unavailable` |

`404` の JSON 例です。

```json
{"detail": "Product not found"}
```

`GET /api/v1/products?limit=0` に対する `422` の例です。`loc` でエラーの場所を判別できます。

```json
{
  "detail": [
    {
      "type": "greater_than_equal",
      "loc": ["query", "limit"],
      "msg": "Input should be greater than or equal to 1",
      "input": "0",
      "ctx": {"ge": 1}
    }
  ]
}
```
