# 商品・機械学習 API 契約

この文書は商品、購入履歴、スキル、機械学習の各 API の実装に対応します。ローカル Compose のベース URL は `http://localhost:8081` です。対話形式で試す場合は [Swagger UI](http://localhost:8081/docs)、型定義を確認する場合は [OpenAPI JSON](http://localhost:8081/openapi.json) を開きます。Cloud Run で公開した後は、そのサービスの HTTPS URL をベース URL に設定します。

## リクエストの共通ルール

- JSON を送るときは `Content-Type: application/json` を付けます。認証必須の API では、ログインしたユーザーの Firebase SDK の `getIdToken()` で得た ID トークンを `Authorization: Bearer <Firebase ID token>` に設定します。
- 商品 ID・価格は整数です。日時は UTC の ISO 8601 文字列で、例では末尾に `Z` が付きます。価格の単位は円です。
- ブラウザから別オリジンで呼ぶ場合は、フロントエンドのオリジンをバックエンドの `CORS_ORIGINS` に登録します。CORS と Firebase 認証の設定は [README](../README.md#cors-の設定) を参照してください。

| メソッドとパス | Firebase 認証 | 成功時 |
| --- | --- | --- |
| `GET /api/v1/products` | 必須 | `200`、商品オブジェクトの配列 |
| `GET /api/v1/products/{product_id}` | 必須 | `200`、商品オブジェクト |
| `POST /api/v1/products` | 必須 | `201`、作成された商品オブジェクト |
| `POST /api/v1/products/{product_id}/purchase-requests` | 必須 | `201`、模擬購入依頼 |
| `POST /api/v1/products/{product_id}/withdraw` | 必須 | `204`、本文なし |
| `GET /api/v1/me/products` | 必須 | `200`、本人の出品一覧 |
| `GET /api/v1/me/skills` | 必須 | `200`、本人のスキル出品一覧 |
| `GET /api/v1/me/purchases` | 必須 | `200`、本人の購入履歴 |
| `POST /api/v1/ml/price-estimate` | 不要 | `200`、参考価格と価格帯 |
| `GET /api/v1/ml/similar-products?product_id=...` | 必須 | `200`、推薦方法と商品オブジェクトの配列 |
| `POST /api/v1/ai/generate-description` | 必須 | `200`、Gemini が生成した説明文の下書き |
| `POST /api/v1/ai/check-listing-hazard` | 必須 | `200`、出品者向けの任意の注意喚起 |

## 大学選択・取引・DM（デモ）

大学選択は表示と取引の絞り込み用です。学生・教職員資格、大学メール、実際の所属を証明する機能ではありません。サーバーが検証した Firebase ID トークンのメールアドレスが、サーバーの開発者設定に一致する場合だけ制限を免除します。メール確認済みかどうかは開発者判定に使いません。許可リストはサーバー設定で管理します。公開 API や FE からの参照・変更はできません。サーバー環境変数 `DEVELOPER_EMAILS` に指定された開発者メールをカンマ区切りで設定します（最大2件）。未設定なら開発者扱いはありません。一般ユーザーのメールアドレスやドメインから大学を推定しません。

### 大学・出品・地点

| API | リクエスト・応答 |
| --- | --- |
| `GET /api/v1/universities` | 認証不要。例 `[{"id":1,"name":"東京大学"},{"id":2,"name":"デモ大学（架空）"}]` |
| `GET /api/v1/me/university` | トークン必須。例 `{"university_id":null,"is_developer":false,"selection_required":true}` |
| `PUT /api/v1/me/university` | トークン必須。本文 `{"university_id":1}`。成功は `200` と上記形式。同じ大学への再送は成功し、他大学への変更は `409`。未知の大学は `404` |
| `GET /api/v1/universities/{id}/meetup-points` | 大学選択済みまたは開発者。取引画面では `{id}` に `listing_university_id`、`?request_id=18` に取引IDを指定。手渡し承認後の当事者に、出品大学の `[{"id":1,"university_id":1,"name":"地点1"}]` 形式の一覧を返す。非当事者、大学違い、手渡し未承認は `404`。取引IDなしの通常の取得は自大学、開発者は指定大学を参照可 |
| `GET /api/v1/meetup-slots` | 大学選択済みまたは開発者。サーバーが今後14日間の30分枠を生成。各行は `{"id":"2026-12-12T03:00:00Z","starts_at_jst":"2026-12-12T12:00:00+09:00"}` |

商品・スキルの一覧と詳細、出品、取引、お気に入り、類似商品は大学選択済みユーザーまたは開発者が利用します。未認証は `401`、未選択は `403`（`Select a university first`）。通常ユーザー同士の取引は同じ大学に限ります。通常ユーザーは自大学の出品と、開発者の全大学向け出品を閲覧・依頼できます。非表示対象の出品への直接アクセスは `404`。開発者は大学未選択でも全大学を閲覧・依頼でき、その出品は全大学向けです。出品時に大学IDや公開範囲を本文で指定できません。`university_id` と `is_global` はサーバー設定の応答項目です。大学未割当の既存出品は通常一覧では非表示です。自己依頼は引き続き `403` です。

### モノの取引

既存の依頼作成、一覧、詳細および `PATCH /api/v1/purchase-requests/{id}` を使用します。承認は `{"action":"approve","selected_method":"campus_meetup"}`。承認だけでは購入・発送・売却を作成しません。拒否は出品者が承認前に、取消は購入者が模擬決済前に可能です。取引は商品につき保留1件です。決済後は予約となり、完了まで編集・取り下げ・別の依頼を拒否します。決済後の取消は `409`。決済は模擬機能で、実際の決済・送金・配送はありません。

| 状態 `fulfillment_status` | 次の操作 |
| --- | --- |
| `null` かつ `status=pending` | 出品者が承認・拒否、購入者が取消 |
| `awaiting_meetup_agreement` | 両者が手渡し地点・日時枠を選択 |
| `awaiting_payment` | 購入者が `PATCH /purchase-requests/{id}/pay`、本文なし |
| `awaiting_campus_meetup` | 待ち合わせ後、購入者が受取確認 |
| `awaiting_box_deposit` | 出品者が `PATCH /purchase-requests/{id}/box-deposit`、本文なし |
| `awaiting_campus_box` | 回収後、購入者が受取確認 |
| `awaiting_shipping` | 出品者が `PATCH /purchase-requests/{id}/shipping` で `mock_label_created → mock_in_transit → mock_delivered` の各状態を順に指定 |
| `awaiting_shipping_receipt` | 配達後、購入者が受取確認 |
| `completed` | 双方が完了履歴を確認 |

表のルートにはすべて `/api/v1` を付けます。受取確認は `PATCH /api/v1/purchase-requests/{id}/complete`、本文なし。購入者のみ実行可能で、ここで購入記録と売却済みを確定します。模擬決済済みの新規取引は完了まで購入履歴には表示せず、取引一覧に表示します。手渡しは合意時刻以降、ボックスは投入後、配送は模擬配達後のみ受取確認可能です。役割違いは `403`、非当事者・対象なしは `404`、順序違反・二重操作は `409`。新規取引の `status` は完了までは `pending`（終端は `purchased`、`rejected`、`cancelled`）です。FE は `fulfillment_status` で操作を切り替えます。予約中も商品自身の `status` は `available` で、別依頼は `409` です。旧版ですでに購入確定した取引は `status=purchased` のまま既存の配送・受取を続けられます。

### 手渡しの合意

`PUT /api/v1/purchase-requests/{id}/meetup` に `{"point_id":1,"slot_id":"2026-12-12T03:00:00Z"}` を送ります。通常ユーザー同士でも開発者参加でも、双方が出品大学の「地点1」〜「地点5」から選択します。他大学の地点は `404` です。キャンパスによる追加制限はありません。地点IDと日時枠IDが完全一致した場合だけ合意し、片方の変更・期限切れで不一致に戻ります。ユーザー入力の場所名や自由日時は受け付けません。サーバーは現在より未来・14日以内・30分境界を UTC で検証し、表示データは JST で返します。決済後は再選択できません。

取引の作成・一覧・詳細・更新の応答に `listing_university_id`（整数または `null`）を含めます。FE は手渡し承認後、例えば `listing_university_id: 1`、取引IDが18なら `GET /api/v1/universities/1/meetup-points?request_id=18` を取得します。この手順は購入者・出品者とも共通です。

大学未割当の出品では `listing_university_id: null` を返し、手渡し承認は `409`（`Listing university is required for campus meetup`）です。大学IDを購入者・出品者のプロフィールから推定しないでください。手渡し出品に大学を割り当てるには、出品者が新規出品前に大学を選択します。既存の未割当出品はこの変更で更新しません。旧ルールで出品大学以外に合意した未決済の取引は、模擬決済時に `409` を返すため、出品大学の地点を選び直してください。決済済み・購入確定済みの受取確認は既存経路を継続します。

成功時は取引オブジェクトを返し、`meetup` は `{"status":"one_selected","buyer":{"point_id":1,"slot_id":"2026-12-12T03:00:00Z","starts_at_jst":"2026-12-12T12:00:00+09:00"},"seller":null}` の形です。状態は `unselected`、`one_selected`、`mismatch`、`agreed`。取引には `approved_at`、`paid_at`、`box_deposited_at`、`reserved` を追加します。

### 金額の表示とDM

金額は一覧・詳細・更新応答すべてで閲覧者別に返します。閲覧者の役割は `viewer_role: "buyer" | "seller"`。商品代金 `price_yen` は共通。購入者側の `estimates` / `settlement` の例は `{"method":"shipping","buyer_delivery_fee_yen":200,"buyer_total_yen":2200}`、出品者側は `{"method":"shipping","sales_fee_yen":200,"seller_box_fee_yen":0,"seller_shipping_cost_yen":460,"seller_proceeds_yen":1340}`。見積・確定送料 `quoted_shipping_yen` / `confirmed_shipping_yen` は出品者だけに返します。相手側の金額キーは省略します。販売手数料10%（円未満切り捨て）、手渡し0円、ボックスは双方100円、配送は購入者200円・出品者は確定模擬送料を負担する既存条件を維持します。

DM は `/api/v1/trades/{kind}/{request_id}`（`kind=product|skill`）を起点にします。既存取引の履歴は参加者が確認できます。DM は参加者かつ取引の大学条件を満たす場合に限ります。

| メソッド | 相対パス | 仕様 |
| --- | --- | --- |
| GET | `/messages?limit=50&before_id=123` | 新しい順。前ページの最小IDを指定するとさらに古いメッセージ。最初は省略 |
| POST | `/messages` | `{"body":"地点1でお願いします"}`。前後空白を除いた1〜2,000文字。成功 `201` |
| GET | `/messages/unread-count` | `{"unread_count":2}` |
| PATCH | `/messages/read` | `{"through_id":123}`。本人宛てで表示し終えたIDまでを既読化し `{"marked_read_count":2}` |

メッセージ例は `{"id":123,"body":"地点1でお願いします","is_mine":false,"created_at":"2026-12-12T00:00:00Z","read_at":null}`。表示のために取得しても自動で既読になりません。添付・公開DMはありません。通知に `message`、`meetup_selected`、`meetup_agreed`、`paid`、`box_deposited`、`mock_label_created` を追加し、既存の配送進展・完了イベントと合わせて相手に送ります。通知には DM 本文・住所・金額を含めません。DM の既読と通知の既読は独立です。

### 既存データの扱い

移行はユーザー・出品に NULL 許容の大学IDを追加し、自動で大学を割り当てません。初回選択は過去の出品を書き換えません。移行後、未割当の出品を公開する場合は、管理者が合意済みの出品者UIDと大学IDを照合し、対象の `products` / `skills` のみに大学IDを設定します。通常ユーザーの選択を訂正するときは、本人の依頼と対象UID・大学IDを人が確認し、関連する承認済み・進行中取引を先に確認してから `users` の選択を訂正してください。旧取引と購入・配送レコードは維持し、大学や決済時刻を推測して埋めません。

管理者が作業する場合は、まず対象ユーザーと出品を読み取りで照合します。大学選択の訂正が必要な場合は、本人の同意を得て進行中のモノ・スキル取引がないことを確認し、承認済みの UID と移動先大学を指定して `users.university_id` と移動が合意された本人の出品だけを同一トランザクションで更新します。想定と対象件数が違えばロールバックします。通常の既存出品の復旧は、本人が初回選択した大学と一致するものについて、対象ID・出品者UID・`university_id IS NULL`・`is_global = FALSE` を条件に1件ずつ確認して割り当てます。旧開発者出品を全大学向けとする場合は、対象 UID が指定アカウントだと管理者が確認し、対象に限って `is_global` を設定します。全件更新やメールドメインによる割り当ては行いません。移行前から大学未選択の利用者は、初回選択後に既存履歴を利用できます。旧取引にDMを使う場合は両者が同じ大学を選択するか、全大学向け出品である必要があります。開発者本人には大学制限を適用しません。

`0008_university_trades` は新しい大学・取引・DM データを含むため、自動ダウングレードを提供しません。本番で適用する前に、復元可能なバックアップを確認してください。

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

`id` は購入記録の ID です。詳細を開くときは `product_id` を使います。`price_yen` と `purchased_at` は購入記録の価格と日時です。`product.title` と `product.image_url` は結合した商品の現在値です。`status: "purchased"` は保存済みの模擬購入が成立したことを表します。配送状態・内訳は購入依頼一覧から取得します。履歴がなければ `[]` です。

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
| `GET /api/v1/skills` | 必須 | `200`、スキル配列 |
| `GET /api/v1/skills/{id}` | 必須 | `200`、スキル |
| `POST /api/v1/skills` | 必須 | `201`、作成したスキル |
| `PATCH /api/v1/skills/{id}` | 必須 | `200`、更新後のスキル |
| `POST /api/v1/skills/{id}/withdraw` | 必須 | `204`、本文なし |
| `POST /api/v1/skills/{id}/requests` | 必須 | `201`、作成した依頼 |
| `GET /api/v1/me/skill-requests?role=buyer\|seller` | 必須 | `200`、自分が当事者の依頼配列 |
| `GET /api/v1/skill-requests/{id}` | 必須 | `200`、当事者だけが取得できる依頼 |
| `PATCH /api/v1/skill-requests/{id}` | 必須 | `200`、更新後の依頼 |
| `PATCH /api/v1/products/{id}` | 必須 | `200`、更新後の商品 |
| `GET /api/v1/me/favorites` | 必須 | `200`、お気に入りの商品オブジェクト配列（モノ） |
| `GET /api/v1/me/favorites/skills` | 必須 | `200`、お気に入りのスキルオブジェクト配列 |
| `PUT /api/v1/products/{id}/favorite` | 必須 | `204`、本文なし |
| `DELETE /api/v1/products/{id}/favorite` | 必須 | `204`、本文なし |
| `PUT /api/v1/skills/{id}/favorite` | 必須 | `204`、本文なし |
| `DELETE /api/v1/skills/{id}/favorite` | 必須 | `204`、本文なし |

配列の API は `limit`（1〜100、既定50）と `offset`（0〜2,147,483,647、既定0）を受け付け、該当なしは `[]` を返します。スキルと依頼は ID 降順、お気に入りは登録日時降順・同時刻なら商品 ID 降順です。`{id}` は 1〜2,147,483,647 の整数です。

### スキル出品と依頼

「取引中」画面には `GET /api/v1/me/skill-requests?role=buyer&active_only=true&limit=20&offset=0` を使います。出品者側は `role=seller` です。`active_only=true` は `requested` と `accepted` を返します。完了一覧では代わりに `completed_only=true` を指定すると `completed` のみ取得できます。両方の既定は `false` で全履歴、両方を `true` にすると `422` です。状態更新には既存の `PATCH /api/v1/skill-requests/{id}`、確認には `GET /api/v1/skill-requests/{id}` を使用し、完了後も当事者だけが同じ依頼オブジェクトを取得できます。非当事者・存在しない依頼は `404` です。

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
- 「お気に入り」画面ではモノを `GET /api/v1/me/favorites?limit=20&offset=0`、スキルを `GET /api/v1/me/favorites/skills?limit=20&offset=0` で取得します。モノとスキルのページ分割は独立しており、各一覧は登録日時降順で同時刻なら各出品ID降順です。応答はそれぞれの商品・スキルオブジェクトの配列で、該当なしは `[]` です。
- 例としてスキル42の登録は `PUT /api/v1/skills/42/favorite`、解除は同じ URL の `DELETE` です。どちらも本文なし。繰り返しても重複せず `204` を返します。モノも `/products/{id}/favorite` で同様です。
- 自分の出品への `PUT` は `403`、存在しない出品・取り下げ済み出品への `PUT` は `404` です。`DELETE` は既に登録がなくても `204` です。本人の出品は一覧に含めません。取り下げ済みも非表示ですが、お気に入りに登録済みの売り切れ商品は一覧に残ります。


## 商品一覧・詳細

`GET /api/v1/products?limit=20&offset=0` は、商品を新しい順（ID 降順）に返します。本文は不要です。クエリの `limit` は整数 1〜100（既定50）、`offset` は整数 0〜2,147,483,647（既定0）です。売り切れも `status: "sold"` で返ります。取り下げ済みの商品は含みません。該当なしは `200` と `[]` です。応答は配列そのもので、総件数は含みません。

`GET /api/v1/products/42` は ID が42の商品を返します。パスの `product_id` は整数 1〜2,147,483,647 です。本文は不要です。対象が存在しなければ `404`、ID の形式や範囲が不正なら `422` です。一覧のクエリが範囲外の場合も `422` です。

以下は商品オブジェクトの例で、一覧の各要素、詳細、出品成功時、推薦の `items` で同じ形式を使います。`brand` と `image_url` は文字列または `null` です。`delivery_methods` は対応する受け取り方法の配列です。`status` は `available` または `sold` です。

```json
{
  "id": 42,
  "seller_uid": "example-seller",
  "university_id": 1,
  "is_global": false,
  "title": "統計学入門",
  "description": "書き込みはありません。",
  "category": "教科書",
  "brand": null,
  "condition": "good",
  "price_yen": 1500,
  "image_url": null,
  "delivery_methods": ["campus_meetup", "shipping"],
  "status": "available",
  "created_at": "2026-12-04T00:00:00Z",
  "updated_at": "2026-12-04T00:00:00Z"
}
```

### 商品カードに表示する危険物警告

商品オブジェクトには、保存済みの警告がある場合だけ `hazard_warning` を含めます。商品一覧・詳細、出品・編集成功時、本人の出品一覧、お気に入り、類似商品の各商品で同じ形式です。次は警告のある商品オブジェクトの抜粋です。

```json
{
  "id": 43,
  "title": "モバイルバッテリー",
  "hazard_warning": {
    "code": "damaged_battery",
    "reason": "膨張や液漏れがある電池の可能性があります。商品の状態と取り扱いを確認してください。"
  }
}
```

FE向けの型は `hazard_warning?: { code: "weapon_like_blade" | "damaged_battery" | "hazardous_material"; reason: string }` です。警告がない場合はキーが省略され、カードに警告や安全表示は出しません。表示用の理由は保存済みコードに対応するBEの固定文言です。一覧・詳細の取得で判定サービスを呼び出しません。 警告がある商品にも既存の大学別閲覧権限を適用します。

商品を作成するときと、編集で商品名または説明文が変わったときに、BEが保存する商品名・説明文の組を判定します。未検知・判定不能・サービス障害では警告を保存せず、編集時は以前の警告を消去します。価格や画像などだけの編集では判定せず、保存済みの警告を維持します。他の編集が重なった場合は最新の商品名・説明文を確認し直し、競合が続けば `409`（`Product text changed concurrently; retry the edit`）を返します。

クライアントは警告コード・理由を送らないでください。出品・編集の本文に `hazard_warning` や `hazard_warning_code` を含むと `422` です。フォーム用の [危険物チェックAPI](#出品前の危険物チェック) の結果は出品・編集時の判定の代わりにはなりません。移行前の既存商品は再判定せず、警告のない状態から始まります。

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

任意の `delivery_methods` は受け取り方法の配列です。省略した新規出品と移行前の既存商品は `["campus_meetup"]` です。編集で全配列を置き換えられます。商品名、説明、カテゴリ、ブランドは前後の空白を取り除きます。成功時は `201` と上記の商品オブジェクトを返します。サーバーが `id` と日時を設定し、`seller_uid` はトークンから取得します。新規商品の `status` は `available` です。トークンの欠落・無効は `401`、`seller_uid` など未定義のキーや必須項目・値の不備は `422`、認証や DB の設定不足は `503` です。

## モノの模擬購入依頼

すべて Firebase ID トークン必須です。買い手と出品者の UID はトークンと商品レコードから特定します。決済、送金、配送業者への請求、実際の集荷・配送・ボックス予約は行いません。

| メソッドとパス | 用途と成功時の応答 |
| --- | --- |
| `POST /api/v1/products/{product_id}/purchase-requests` | 購入者が依頼を作成。配送希望を含む場合は模擬見積もりを計算・保存。 `201` |
| `GET /api/v1/me/purchase-requests?role=buyer\|seller` | 購入者本人、または出品者本人の商品への依頼一覧。 `200` |
| `GET /api/v1/purchase-requests/{request_id}` | 当事者が状態・送料・模擬精算を取得。完了後も `200` |
| `PATCH /api/v1/purchase-requests/{request_id}` | 出品者が承認または拒否、購入者が保留中の依頼を取消。 `200` |
| `PUT /api/v1/purchase-requests/{request_id}/meetup` | 当事者が地点・日時枠を選択。 `200` |
| `PATCH /api/v1/purchase-requests/{request_id}/pay` | 購入者の模擬決済。本文なし、`200` |
| `PATCH /api/v1/purchase-requests/{request_id}/box-deposit` | 出品者が投入を記録。本文なし、`200` |
| `PATCH /api/v1/purchase-requests/{request_id}/shipping` | 出品者が模擬配送状態を次へ進める。 `200` |
| `PATCH /api/v1/purchase-requests/{request_id}/complete` | 購入者本人が受け取りを確認して取引を完了。本文なし、`200` |

商品登録・編集の `delivery_methods` と依頼の `requested_methods` は重複のない1〜3件の配列です。

| 値 | 意味 |
| --- | --- |
| `campus_meetup` | 学内で手渡し |
| `campus_box` | 学内ボックス |
| `shipping` | 通常配送（デモでは模擬） |

### 購入依頼の作成・一覧

商品 ID は URL に指定します。依頼の方法は、商品が提供する方法から選びます。配送を含む場合だけ `shipping_destination` が必須です。出品・購入依頼のどちらでも荷物サイズ・重量は送信しません。以下は架空入力の例です。

```json
{
  "requested_methods": ["campus_meetup", "shipping"],
  "shipping_destination": {
    "postal_code": "1000000",
    "address_line": "架空の配送先"
  }
}
```

郵便番号はハイフンなし7桁、住所欄は1〜240文字です。配送を選ばない依頼では配送先を送れません。荷物の寸法・重量や送料を購入者・出品者が送ると `422` です。デモには実際の住所を使わないでください。

一覧は `GET /api/v1/me/purchase-requests?role=seller&active_only=true&limit=20&offset=0` のように呼び出します。`role` は必須です。ID の降順、`limit` は1〜100（既定50）、`offset` は0〜2,147,483,647（既定0）です。既定の `active_only=false` は全履歴、`true` は `pending` と、購入確定後に受け取りが完了していない取引を含みます。例えば `GET /api/v1/me/purchase-requests?role=buyer&completed_only=true` で受け取り完了履歴を取得できます。両方の絞り込みを `true` にすると `422`、該当しなければ `[]` です。「取引中」ではこの一覧と [スキル依頼一覧](#スキル出品と依頼)に同じ役割・`active_only=true` を指定してください。両一覧は個別にページ分割します。

配送先は購入者と出品者の依頼 API の応答にだけ含まれます。拒否・取消、または配送以外での承認時に配送先と、旧版から残っている場合は荷物情報を消去します。模擬配送を選んだ場合は依頼記録に保持します。

### 取引レスポンス例

以下は模擬配送済みで購入者の受取確認を待つ取引の、購入者向け応答です。一覧・詳細・更新は同じ形式です。出品者向けの金額の形は [金額の表示とDM](#金額の表示とdm) を参照。見積中は `estimates` を表示し、精算確定後は `settlement` を使用します。

```json
{
  "id": 18,
  "product_id": 42,
  "listing_university_id": 1,
  "product": {"id":42,"title":"統計学入門","image_url":null},
  "buyer_uid": "example-buyer",
  "seller_uid": "example-seller",
  "viewer_role": "buyer",
  "status": "pending",
  "requested_methods": ["shipping"],
  "selected_method": "shipping",
  "purchase_id": null,
  "price_yen": 2000,
  "simulation": true,
  "settlement_status": "mock_settled",
  "shipping_destination": {"postal_code":"1000000","address_line":"架空の配送先"},
  "mock_tracking_number": "MOCK-EXAMPLE",
  "shipping_status": "mock_delivered",
  "fulfillment_status": "awaiting_shipping_receipt",
  "completed_at": null,
  "approved_at": "2026-12-12T00:00:00Z",
  "paid_at": "2026-12-12T00:05:00Z",
  "box_deposited_at": null,
  "reserved": true,
  "meetup": null,
  "created_at": "2026-12-11T00:00:00Z",
  "updated_at": "2026-12-12T02:00:00Z",
  "estimates": [],
  "settlement": {"method":"shipping","buyer_delivery_fee_yen":200,"buyer_total_yen":2200}
}
```

配送状態更新の本文例は `{"status":"mock_label_created"}` です。この操作で模擬追跡番号と送料を記録します。`settlement_status` は `estimated`、`mock_settled`、内訳のない `none` のいずれかです。配達前の受取確認は `409` と `{"detail":"Mock shipment has not been delivered"}` を返します（模擬決済前は `Purchase is not awaiting receipt`）。

### 手数料・見積と模擬精算

販売手数料は商品価格の10%（1円未満切り捨て）で、出品者負担です。購入者合計は商品価格＋購入者負担額です。

| 受け取り方法 | 購入者の追加負担 | 出品者の受取額 |
| --- | ---: | --- |
| 手渡し | 0円 | 商品価格 − 販売手数料 |
| ボックス | 100円 | 商品価格 − 販売手数料 − 100円 |
| 通常配送 | 200円 | 商品価格 − 販売手数料 − 配送業者の模擬送料 |

通常配送の実費相当は模擬 Re:Campus が立て替える想定です。見込額は見積送料を、精算額は確定送料を差し引きます。差し引きで受取額が負になる場合も計算結果を返し、実際の請求や送金は発生しません。購入履歴の `price_yen` は従来どおり商品価格です。送料・手数料を含む内訳は取引一覧を使います。

送料はサーバー内の模擬荷物（1 kg、20×10×10 cm）と配送先の郵便番号をもとに計算し、`MOCK_SHIPPING_RATES_JSON` で設定できます。既定は基本300円、1 kg ごと80円、三辺合計20 cm ごと40円（重量・寸法は切り上げ）、郵便番号先頭が0または9ならデモ用加算150円です。例の見積・確定の差を再現するには `{"confirmation_adjustment_yen":75}` を設定します。ここで使う設定キーは `base_yen`、`per_kg_yen`、`per_20cm_yen`、`remote_surcharge_yen`、`confirmation_adjustment_yen` です。省略されたキーは既定値を使います。差額は依頼作成時の設定を見積と一緒に保存し、同じ依頼の模擬配送手配時に設定が変わっても再計算しません。確定送料の下限は0円です。

### エラーと旧 API

- `401` はトークンなし・無効、`403` は自己依頼や買い手・出品者の権限違い、`404` は商品・依頼が見つからない場合、または依頼の非当事者です。
- `409` は売り切れ、同じ商品に既に保留中の依頼がある、承認済みなどで保留中ではない場合。保留中の依頼がある商品は編集・取り下げも `409` です。
- `422` は未提供の受け取り方法、希望外の最終方法、配送情報やページ分割の不備、クライアント指定の UID・送料など未定義の項目です。`503` は認証・DB の設定不足や模擬配送プロバイダーの異常です。
- 旧 `POST /api/v1/products/{product_id}/purchase` は即時購入を行わず、認証済みなら `409` と `{"detail":"Direct purchase is disabled; create a purchase request"}` を返します。画面は購入依頼 API に切り替えてください。

## 取引通知

すべて Firebase ID トークン必須です。通知は取引の状態更新と同じトランザクションで保存し、操作したユーザーの相手にだけ届きます。既存履歴から遡って通知を作成しません。

| 発生条件 | `event` | 受信者 |
| --- | --- | --- |
| モノ・スキルの依頼作成 | `requested` | 出品者 |
| 出品者の承認・拒否 | `accepted` / `rejected` | 購入者・依頼者。スキル状態の `declined` は通知では `rejected` |
| 購入者・依頼者の取消 | `cancelled` | 出品者 |
| 手渡しの選択・合意 | `meetup_selected` / `meetup_agreed` | 操作した人の相手 |
| 模擬決済 | `paid` | 出品者 |
| ボックス投入 | `box_deposited` | 購入者 |
| 模擬配送の手配・進行・到着 | `mock_label_created` / `mock_in_transit` / `mock_delivered` | 購入者 |
| 取引DMを送信 | `message` | DM受信者 |
| 購入者の受取確認（手渡し・ボックス・配送） | `completed` | 出品者 |
| スキル依頼の完了 | `completed` | 依頼者 |

状態遷移は同じ種別・依頼ID・イベントにつき1件です。DMはメッセージ単位、待ち合わせは変更単位で通知します。失敗した操作や一度処理された遷移の再実行では増えません。通知の `listing_title` は関連するモノまたはスキルの現在の出品名です。取り下げ済みでも参照できます。関連レコードを取得できない場合は `null` です。通知に住所や取引価格は含まれません。`kind` が `product` なら `GET /api/v1/purchase-requests/{request_id}`、`skill` なら `GET /api/v1/skill-requests/{request_id}` を開きます。

| メソッド・パス | リクエストと結果 |
| --- | --- |
| `GET /api/v1/me/notifications?unread_only=true&limit=20&offset=0` | 自分宛ての通知をID降順で返す。既定は全件。limitの既定50・最大100、offsetの既定0 |
| `GET /api/v1/me/notifications/unread-count` | `200` と `{"unread_count":2}`。ページ分割に関係なく、自分宛ての未読の合計 |
| `PATCH /api/v1/me/notifications/{notification_id}/read` | 本文なし。自分宛ての通知にサーバーの既読時刻を記録し、`200` と通知オブジェクトを返す |
| `PATCH /api/v1/me/notifications/trades/{kind}/{request_id}/read` | 本文なし。対象取引に紐づく自分宛ての未読を一括で既読にし、`200` と変更件数を返す |

```json
[
  {
    "id": 85,
    "kind": "product",
    "request_id": 18,
    "event": "accepted",
    "listing_title": "架空の教科書",
    "created_at": "2026-12-11T01:00:00Z",
    "read_at": null
  }
]
```

`read_at: null` は未読です。個別既読化で返るオブジェクトは同じ形で、`read_at` に UTC 時刻が入ります。再度 PATCH しても初回の既読時刻を返します。一覧・件数・取引詳細の取得では既読になりません。存在しない通知・他人宛ての通知の個別既読化は `404`、トークンなし・無効は `401` です。

FE は取引詳細の取得に成功した後、例えば `PATCH /api/v1/me/notifications/trades/product/18/read` を呼び出します。スキルの場合は `product` の代わりに `skill` を使います。通知一覧のページ分割に関係なく、本人宛ての未読がすべて対象です。既読済みの時刻は変更しません。対象がなければ `200` と `{"marked_read_count":0}` が返ります。相手側の通知は対象外です。

```json
{
  "marked_read_count": 2
}
```

メール通知は行いません。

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

閲覧できる大学の出品に絞ったうえで、対象商品を除いた販売中の新しい出品200件までから候補を選びます。`items` は商品オブジェクトの配列で、候補がなければ空配列です。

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

## 出品前の危険物チェック

`POST /api/v1/ai/check-listing-hazard` は Firebase ID トークンが必要です。商品フォームのテキストだけを検査し、出品の保存・公開・停止・削除には関与しません。BE が既存の Vertex AI / Gemini 接続を使います。画像・URL・資格情報は送信しません。

```json
{"title":"モバイルバッテリー","description":"バッテリー本体が膨張しています。"}
```

入力は `title`（1〜120文字）と `description`（1〜4,000文字）が必須です。前後空白を除いた長さを使い、未定義のキーは `422` です。

| HTTP | 判定と応答例 | FEの扱い |
| --- | --- | --- |
| `200` | `{"status":"warning","warning":{"code":"damaged_battery","reason":"膨張や液漏れがある電池の可能性があります。商品の状態と取り扱いを確認してください。"}}` | `warning.reason` を注意喚起として表示する。出品操作は継続可能 |
| `200` | `{"status":"no_warning","warning":null}` | 警告や安全を保証するメッセージを表示しない |
| `200` | `{"status":"inconclusive","warning":null}` | 根拠が不足している。危険物の警告は表示しない |
| `401` | Firebase ID トークンの欠落・無効。既存の `detail` 形式 | 認証エラーとして扱う |
| `422` | 入力エラー。既存のバリデーションエラー形式 | 入力欄を案内する |
| `503` | `{"detail":"Gemini project is not configured"}` または `{"detail":"Listing hazard check is unavailable"}`。プロバイダー障害・タイムアウト・不正な判定応答も後者 | 危険物の警告を出さず、必要ならチェックできなかったことだけを案内する。チェックの失敗で出品を止めない |

初期の警告コードは `weapon_like_blade`（武器として記載された、または武器を主用途とする可能性が高い刃物）、`damaged_battery`（膨張や液漏れが記載された電池）、`hazardous_material`（爆発性や強い毒性が明示された物質）です。一般的な「包丁」「ナイフ」という単語だけでは警告しないよう判定します。BE はモデルの判定を構造化して検証し、警告には入力に存在する根拠を求めます。FE に返す理由はBEで定義した短文で、モデルの任意の文章や数値の信頼度を含みません。

このチェックで扱うのは今回指定された範囲の安全上の注意喚起です。確認できたリポジトリ内には、これを規約違反と判断するための出品ルールが見つかっていません。メルカリの各ガイドは参考資料です。メルカリ固有の禁止項目を判定に取り込んでいません。 [武器として使用される可能性が高い品のガイド](https://help.jp.mercari.com/guide/articles/910/)・[危険物のガイド](https://help.jp.mercari.com/guide/articles/883/)・[禁止品一覧](https://help.jp.mercari.com/guide/articles/259/)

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
