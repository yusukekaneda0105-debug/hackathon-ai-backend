# 商品・機械学習 API 契約

この文書は商品、購入履歴、スキル、機械学習の各 API の実装に対応します。ローカル Compose のベース URL は `http://localhost:8081` です。対話形式で試す場合は [Swagger UI](http://localhost:8081/docs)、型定義を確認する場合は [OpenAPI JSON](http://localhost:8081/openapi.json) を開きます。Cloud Run で公開した後は、そのサービスの HTTPS URL をベース URL に設定します。

## リクエストの共通ルール

- JSON を送るときは `Content-Type: application/json` を付けます。認証必須の API では、ログインしたユーザーの Firebase SDK の `getIdToken()` で得た ID トークンを `Authorization: Bearer <Firebase ID token>` に設定します。
- 商品 ID・価格は整数です。日時は UTC の ISO 8601 文字列で、例では末尾に `Z` が付きます。価格の単位は円です。
- ブラウザから別オリジンで呼ぶ場合は、フロントエンドのオリジンをバックエンドの `CORS_ORIGINS` に登録します。CORS と Firebase 認証の設定は [README](../README.md#cors-の設定) を参照してください。

| メソッドとパス | Firebase 認証 | 成功時 |
| --- | --- | --- |
| `GET /api/v1/products` | 不要 | `200`、商品オブジェクトの配列 |
| `GET /api/v1/products/{product_id}` | 不要 | `200`、商品オブジェクト |
| `POST /api/v1/products` | 必須 | `201`、作成された商品オブジェクト |
| `POST /api/v1/products/{product_id}/purchase` | 必須 | `201`、購入記録 |
| `POST /api/v1/products/{product_id}/withdraw` | 必須 | `204`、本文なし |
| `GET /api/v1/me/products` | 必須 | `200`、本人の出品一覧 |
| `GET /api/v1/me/skills` | 必須 | `200`、本人のスキル出品一覧 |
| `GET /api/v1/me/purchases` | 必須 | `200`、本人の購入履歴 |
| `POST /api/v1/ml/price-estimate` | 不要 | `200`、参考価格と価格帯 |
| `GET /api/v1/ml/similar-products?product_id=...` | 不要 | `200`、推薦方法と商品オブジェクトの配列 |
| `POST /api/v1/ai/generate-description` | 必須 | `200`、Gemini が生成した説明文の下書き |

## 出品した商品・購入した商品

この節の3つの API は `Authorization: Bearer <Firebase ID token>` が必要で、本文は送りません。検証済みトークンの UID で絞り込んでからページ分割します。受け付けるクエリ項目は `limit`（整数1〜100、既定50）と `offset`（整数0〜2,147,483,647、既定0）だけです。`uid` などの未定義パラメーターは `422` です。

成功時は `200` と JSON 配列です。件数や次ページの URL は含みません。例えば `limit=20&offset=0` の次は `limit=20&offset=20` です。返った件数が `limit` 未満、または次のページが `[]` なら末尾です。新規出品・購入で一覧が更新されたときは、先頭ページから読み直してください。

### GET /api/v1/me/products

例は `GET /api/v1/me/products?limit=20&offset=0` です。[商品一覧・詳細](#商品一覧詳細)と同じ商品オブジェクトを ID 降順で返します。取り下げていない商品だけを返します。`status` は `available`（販売中）または `sold`（売り切れ）です。価格は現在の出品価格 `price_yen`、出品日時は `created_at` を使います。別のユーザーの出品は含まれません。

### GET /api/v1/me/skills

例は `GET /api/v1/me/skills?limit=20&offset=0` です。本人のスキル出品だけを `created_at` の降順、同時刻なら ID の降順で返します。「出品した商品」ページでは、モノの一覧とは別にこの API を呼びます。認証・ページ分割・エラーはこの節の共通ルールに従います。

```json
[
  {
    "id": 42,
    "title": "Python の基礎を一緒に学ぶ",
    "image_path": "skill-photos/example-seller/550e8400-e29b-41d4-a716-446655440000.webp",
    "price_type": "hourly",
    "price_yen": 1500,
    "created_at": "2026-12-07T02:00:00Z",
    "status": "active",
    "has_active_requests": true
  }
]
```

- `image_path` は画像がなければ `null` です。`price_type` は `fixed`、`hourly`、`quote` で、見積もりでは `price_yen` が `null` の場合があります。現行の掲載状態は `status: "active"` です。
- 取り下げたスキルは `withdrawn_at` を記録し、公開一覧・詳細・本人の出品一覧から非表示にします。依頼履歴は保持します。
- `POST /api/v1/skills/{id}/withdraw` は販売中スキルを出品者本人が取り下げます。進行中の依頼（`requested` / `accepted`）がある場合は `409` で拒否します。取り下げ後は新しい依頼を受け付けません。
- `has_active_requests` は `requested` または `accepted` の依頼が1件でもあるとき `true` です。`true` のときは編集ボタンを無効にし、進行中の依頼がある旨を表示できます。取得後に状態が変わる場合もあるため、`false` のときも PATCH の `409` を処理してください。編集フォームの初期値は詳細 API `GET /api/v1/skills/{id}` から取得します。

### GET /api/v1/me/purchases

例は `GET /api/v1/me/purchases?limit=20&offset=0` です。本人の購入記録を `purchased_at` の降順、同時刻なら購入 ID の降順で返します。

```json
[
  {
    "id": 7,
    "product_id": 42,
    "price_yen": 1500,
    "purchased_at": "2026-12-04T01:00:00Z",
    "status": "purchased",
    "product": {
      "id": 42,
      "title": "統計学入門",
      "image_url": null
    }
  }
]
```

`id` は購入記録の ID です。詳細を開くときは `product_id` を使います。`price_yen` と `purchased_at` は購入記録の価格と日時です。`product.title` と `product.image_url` は結合した商品の現在値です。`status: "purchased"` は保存済みの模擬購入が成立したことを表します。配送や手渡しの進捗を表す値はありません。履歴がなければ `[]` です。

### 履歴 API のエラー例

| 状況 | 応答 |
| --- | --- |
| トークンがない | `401`、`{"detail":"Firebase ID token required"}` |
| トークンが無効・期限切れ | `401`、`{"detail":"Invalid or expired Firebase ID token"}` |
| `limit=0`、`offset=-1`、`uid=other-user` など | `422`、`detail` 配列の `loc` は例として `["query","limit"]` |
| 認証・DB の設定不足 | `503`、例として `{"detail":"Database configuration is missing or invalid"}` |

## スキル・商品編集・お気に入り

| メソッドとパス | Firebase 認証 | 成功時 |
| --- | --- | --- |
| `GET /api/v1/skills` | 不要 | `200`、スキル配列 |
| `GET /api/v1/skills/{id}` | 不要 | `200`、スキル |
| `POST /api/v1/skills` | 必須 | `201`、作成したスキル |
| `PATCH /api/v1/skills/{id}` | 必須 | `200`、更新後のスキル |
| `POST /api/v1/skills/{id}/withdraw` | 必須 | `204`、本文なし |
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
- 画像を指定する場合は、後述の `image_path` を使います。任意の `duration_minutes` は正の JSON 整数（最大 2,147,483,647）または `null` です。スキルの応答には入力項目に加え `id`、`seller_uid`、`status: "active"`、`created_at`、`updated_at` が含まれます。出品者 UID はトークンから取得します。
- 依頼の本文は `{"message":"初めてですが受講できますか？"}` です。1〜2,000文字のメッセージが必須で、依頼者 UID はトークンから取得します。自分のスキルへの依頼は `403` です。応答と履歴には `id`、`skill_id`、`seller_uid`、`requester_uid`、`message`、`status`、`created_at`、`updated_at`、`skill`（`id`、`title`、`price_type`、`price_yen`）が含まれます。作成時は `requested` です。決済やスキルの価格予測はありません。
- 状態更新の本文は `{"status":"accepted"}` の形式です。出品者は `requested → accepted / declined`、`accepted → completed` が可能で、依頼者は `requested / accepted → cancelled` が可能です。状態の再設定や終端状態からの更新は `409`、当事者の役割にない操作は `403`、依頼が存在しない場合や当事者以外からの更新は `404` です。

### スキル出品の編集

`PATCH /api/v1/skills/42` に Firebase ID トークンを付け、変更するキーだけを JSON で送ります。

```json
{
  "title": "Python の基礎を一緒に学ぶ",
  "price_type": "quote",
  "price_yen": null,
  "duration_minutes": 45,
  "image_path": null
}
```

- 編集可能なキーは `title`、`description`、`category`、`price_type`、`price_yen`、`delivery_mode`、`duration_minutes`、`image_path` です。省略したキーは維持します。`null` で消せるのは `duration_minutes`、`image_path`、見積もり形式の `price_yen` です。固定・時間単価に変更するときは、変更後に正の金額が必要です。出品者 UID や依頼状態は送れません。
- 成功時は `200` と更新後の [スキルオブジェクト](#スキル出品と依頼)を返します。本人の出品でも、`requested` または `accepted` の依頼が1件でもあれば、全項目の編集を拒否します。編集と依頼作成は同じ出品のロックを取り、依頼に保存する条件が途中で変わらないようにします。
- 依頼の `status`、`message`、日時は出品編集で変わりません。依頼応答の `skill` は従来どおり `id`、`title`、`price_type`、`price_yen` を含み、これらは保存した条件を返します。追加の `terms` は編集可能な全項目と `source` を含みます。`source: "at_request"` は依頼作成時の条件です。従来の依頼は真の依頼時点の値を復元できないため `source: "legacy_baseline"` を付けます。初回編集までは現在確認できる出品値を返し、初回編集でその直前の値を固定します。

成功時の応答例です。

```json
{
  "id": 42,
  "seller_uid": "example-seller",
  "title": "Python の基礎を一緒に学ぶ",
  "description": "初めての方向けに変数と条件分岐を練習します。",
  "category": "プログラミング",
  "price_type": "quote",
  "price_yen": null,
  "delivery_mode": "both",
  "duration_minutes": 45,
  "image_path": null,
  "status": "active",
  "created_at": "2026-12-06T02:00:00Z",
  "updated_at": "2026-12-07T02:00:00Z"
}
```

| 状況 | 応答 |
| --- | --- |
| トークンがない、無効・期限切れ | `401`、例として `{"detail":"Firebase ID token required"}` |
| 他人の出品を編集 | `403`、`{"detail":"Only the seller can edit this skill"}` |
| 対象のスキルが存在しない | `404`、`{"detail":"Skill not found"}` |
| 進行中の依頼がある | `409`、`{"detail":"Skill has active requests"}` |
| 空の本文、未定義のキー、不正な ID、値や更新後の料金の不備 | `422`、`detail` は入力エラーの配列 |
| 他人の画像パスを指定 | `422`、`{"detail":"Skill image must belong to the seller"}` |
| 認証・DB の設定不足 | `503`、例として `{"detail":"FIREBASE_PROJECT_ID is missing"}` |

### スキル画像

`POST /api/v1/skills` と `PATCH /api/v1/skills/{id}` は任意の `image_path` を受け取ります。スキル作成・編集・一覧・詳細の応答に `image_path` が含まれ、画像がなければ `null` です。

- 1出品につき1枚。例は `skill-photos/example-seller/550e8400-e29b-41d4-a716-446655440000.webp` です。固定の保存先名、出品者 UID、小文字の UUID、`.jpg`・`.png`・`.webp` のいずれかを使います。BE はパスの形式と、UID 部分が検証済みの出品者 UID と一致することを確認します。URL やバケット名は受け付けません。オブジェクトの存在や画像内容は BE では確認しません。
- FE は同じ Firebase プロジェクトの設定済みバケットに新規パスでアップロードしてから、アップロードした参照の `fullPath` を送ります。更新で `image_path: null` を送ると出品から画像参照を外します。画像の置換や参照解除で古いファイルを削除する処理はありません。
- 現行の Storage ルールは `product-photos` のみ許可しています。スキル用の [Storage ルール差分案](SKILL_IMAGE_STORAGE.md) の確認・適用前は、画像なしでスキルを出品・編集できます。画像取得権限がない場合にも「写真なし」等の表示へ切り替えます。

### 商品編集とお気に入り

- 商品編集は `{"price_yen":1800}` のように変更する項目だけ送ります。編集可能なのは出品リクエストと同じ項目です。省略された項目は維持し、`brand` と `image_url` は `null` で消せます。空の本文や `seller_uid`、`status` などの未定義項目は `422`、対象商品がなければ `404` です。出品者本人以外は商品の状態にかかわらず `403` です。出品者本人は販売中の商品を編集でき、売り切れ商品の編集は `409 Conflict`（`{"detail":"Product is already sold"}`）を返します。
- `POST /api/v1/products/{id}/withdraw` は出品者本人の販売中商品を取り下げます。成功時は `204`（本文なし）。販売中の商品だけが対象で、売り切れは `409`、他人の商品は `403`、存在しない商品または取り下げ済み商品は `404` です。物理削除はせず `withdrawn_at` を記録するため、購入履歴の参照は保たれます。取り下げた商品は公開一覧・商品詳細・本人の出品一覧・お気に入り・類似商品候補から除外します。
購入記録には購入時点の価格が残ります。
- お気に入りの `PUT` と `DELETE` は本文不要です。繰り返しても重複せず `204` を返します。対象商品が存在しない、または取り下げ済みの場合は `PUT` が `404`、`DELETE` は解除済みとして `204` です。一覧はトークンの UID で絞り込み、売却済みの商品を含みますが、取り下げ済みの商品は含みません。

## 商品一覧・詳細

`GET /api/v1/products?limit=20&offset=0` は、商品を新しい順（ID 降順）に返します。本文は不要です。クエリの `limit` は整数 1〜100（既定50）、`offset` は整数 0〜2,147,483,647（既定0）です。売り切れも `status: "sold"` で返ります。取り下げ済みの商品は含みません。該当なしは `200` と `[]` です。応答は配列そのもので、総件数は含みません。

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
