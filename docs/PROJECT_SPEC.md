# Product spec — 学生向けリユースフリマ

更新日: 2026-12-03 / 個人開発 / UTTC AIコース  
根拠: [UTTCハッカソン概要](https://app.notion.com/p/utokyotechclub/hackathon-3b4b8178296f80288c68c77b71d5a308)

## 1. 方針
学生向けに教科書・参考書・電卓・PC周辺機器などを出品/購入できるリユースフリマを作る。出品者には中古価格の目安を示し、購入者には特徴の近い商品を見つけやすくする。価値は、学生が必要なものを手頃に入手し、不要になったものを次の学生へ回せること。学生身分の確認や大学メール制限はMVPでは行わない。

## 2. 期限・提出
- フォーム締切: 2026-12-09(水) 23:59 JST。12/9は提出と最終確認にあてる。
- Demo Day: 12/12。デモ用ユーザー/商品データを準備し、短い発表で一連の流れを実演する。
- 個人用FE/BEリポジトリURL、ブランチ、デプロイURL等をフォームに記載する。

## 3. AIコース必須要件
- Reactフロントエンド、Pythonバックエンド
- Google Gemini APIを利用するAI機能（UTTC管理の認証情報・UTTC負担で利用）
- ユーザー登録・認証
- 商品出品（商品情報入力）
- 購入フロー（決済API不要）
- 教師あり学習による商品予測/分類を1つ
- 教師なし学習によるラベルなしデータの構造発見を1つ
- FEはVercel、BEはCloud Run、DBはCloud SQLへデプロイ

概要が挙げるデータ候補: MerRec、Amazon Reviews 2023、Kaggle eCommerce behavior data。全量利用は不要で、部分利用または自前データも可。小さく再現できるサンプルを選び、出典・対象件数・利用条件を記録する。概要の具体的な流れは、UI/DB/API設計、設計レビュー、早期デプロイ、API/FE連携、AI/ML連携、デモ準備を推奨している。

## 4. MVP画面とフロー
1. サインアップ/ログイン
2. 商品一覧
3. 商品詳細（類似商品を表示）
4. 出品フォーム（タイトル、説明、カテゴリ、任意ブランド、状態、希望価格、価格目安）
5. 購入確認
6. 購入完了
7. 購入履歴（余裕があれば）

出品: 登録→ログイン→商品入力→価格目安→出品。購入: ログイン→一覧/詳細→類似商品→購入依頼→出品者が受け取り方法を選んで承認→購入者が模擬決済→方法ごとの受け渡し→購入者が受取確認→完了。
カート、実決済、レビュー、学生身分確認はスコープ外。モノ・スキルの取引には当事者専用DMを使う。

## 5. ML/AI機能
### 教師あり: 中古価格の目安
- 商品名/カテゴリ/ブランド（任意）/状態などを特徴量にして、学習済み回帰モデルが価格の目安（円）を返す。
- 出品者は希望価格を自由に決められる。予測値は保証ではなく参考値と表示。
- データ候補はAmazon Reviews 2023の小さな価格付き商品メタデータサンプル。取得と利用条件を確認し、難しければ要件で許容された小規模自前データを使い、その限界を説明する。
- 学習/評価を分離し、データ件数、評価指標、前処理、モデル版を記録する。
- API案: POST /api/v1/ml/price-estimate → estimated_price_yen, range_low_yen, range_high_yen, model_version。

### 教師なし: 類似商品グループ
- 商品のカテゴリ、価格、状態、タイトル等から、正解ラベルを使わずクラスタリングする。
- 商品詳細に同じグループの出品を「似ている商品」として表示。
- 前処理、特徴量、クラスタ数、件数を記録する。初期データ/モデル未ロード時の分かりやすいフォールバックを設ける。
- API案: GET /api/v1/ml/similar-products?product_id=...

### Gemini API（必須）
AIコースの技術スタック上、Gemini APIの利用は必須要件として扱う。MVPでは出品情報から商品説明文の下書きを生成する。UTTC支給キー、またはUTTC管理のVertex AI認証を使い、利用料はUTTC管理のプロジェクト/請求先に計上する。個人キー・個人課金は使わない。必要な認証情報やクォータが未設定なら、早めに運営へ依頼し、機能をスキップしたまま提出しない。Geminiが一時的に利用できなくても、認証・出品・購入等の基本フローは利用できるようにする。

この実装では、Vertex AI経由で出品の商品説明文の下書きを生成する。設定手順は [Gemini / Vertex AI 設定手順](GEMINI_SETUP.md) を参照。

## 6. 認証・構成
- FE: 既存のReact + TypeScript + Vite repo、Firebase Authの再利用可否を確認、Vercel。
- BE: Python + FastAPI、Cloud Run（必須）。UTTC管理プロジェクトと請求先で運用する。
- DB: Cloud SQL MySQL（必須）。まずUTTC管理プロジェクト内の既存資源を再利用し、無ければUTTC負担のプロジェクト内に構築する。個人課金になるリソースは作成しない。
- FEはFirebase ID tokenをAuthorization: Bearerで送る案。BEはFirebase Admin等で検証する。サービスアカウント秘密鍵をGitHubへ置かず、Cloud Runサービスアカウント等を使う。既存コードを確認してから実装を確定。
- APIはHTTPS JSON。既存FEのWebSocket/投稿UIは無理に流用せず、必要な認証部を確認してHTTP API中心へ移行。
- secretsはローカル/ホスティング環境変数で管理し、.envはコミットしない。

## 7. DB案
users: firebase_uid (PK), email, display_name, university_id (nullable), created_at
products: id (PK), seller_uid, title, description, category, brand (nullable), condition (like_new/good/fair), price_yen, image_url (nullable), status (available/sold), delivery_methods, university_id (nullable), is_global, withdrawn_at (nullable), created_at, updated_at
purchases: id (PK), product_id (unique), buyer_uid, purchased_at, price_yen (購入時点価格)

購入依頼は product_purchase_requests に保存し、商品ごとに保留中は1件まで。承認・模擬決済・受け渡し準備・受取確認を個別に記録する。模擬決済後は予約を維持し、購入者の受取確認時に同じDBトランザクションで購入を保存し、商品を売り切れにする。配送は MockShippingProvider の見積、追跡番号、確定送料を使う。実際の配送・決済・送金は発生しない。

スキルに `university_id` と `is_global` を追加する。大学と大学内地点は `universities` と `meetup_points`、モノ・スキル取引のDMは `trade_messages` に保存する。既存ユーザー・出品の大学は未割当で移行し、既存の購入・配送を維持する。

## 8. API案
- GET /health
- GET /api/v1/universities、GET/PUT /api/v1/me/university（大学選択）
- GET /api/v1/universities/{id}/meetup-points、GET /api/v1/meetup-slots（地点・枠）
- GET /api/v1/products
- GET /api/v1/products/{product_id}
- POST /api/v1/products (認証必須)
- POST /api/v1/products/{product_id}/purchase-requests（購入依頼）
- GET /api/v1/me/purchase-requests?role=buyer|seller（本人の取引一覧）
- PATCH /api/v1/purchase-requests/{request_id}（承認・拒否・取消）
- PUT /api/v1/purchase-requests/{request_id}/meetup、PATCH /api/v1/purchase-requests/{request_id}/pay、PATCH /api/v1/purchase-requests/{request_id}/box-deposit（合意・模擬決済・投入）
- GET/POST /api/v1/trades/{kind}/{id}/messages と GET /messages/unread-count、PATCH /messages/read（取引DM）
- PATCH /api/v1/purchase-requests/{request_id}/shipping（模擬配送状態）
- PATCH /api/v1/purchase-requests/{request_id}/complete（購入者の模擬受取確認。配送は模擬配達後）
- GET /api/v1/purchase-requests/{request_id}、GET /api/v1/skill-requests/{request_id}（当事者の取引詳細・完了履歴）
- GET /api/v1/me/favorites、GET /api/v1/me/favorites/skills（自分以外の出品のお気に入り）
- GET /api/v1/me/notifications、GET /api/v1/me/notifications/unread-count、PATCH /api/v1/me/notifications/{notification_id}/read（相手側への取引通知）
- PATCH /api/v1/me/notifications/trades/{kind}/{request_id}/read（取引単位で本人宛てを一括既読）
- POST /api/v1/products/{product_id}/withdraw (認証必須、出品者本人の販売中商品を非表示にする)
- GET /api/v1/me
- GET /api/v1/me/products（認証必須、本人のモノ出品一覧）
- GET /api/v1/me/skills（認証必須、本人のスキル出品一覧と進行中の依頼の有無）
- GET /api/v1/me/purchases（認証必須、本人の模擬購入履歴）
- PATCH /api/v1/skills/{skill_id}（認証必須、出品者本人のみ。進行中の依頼があれば `409`）
- POST /api/v1/skills/{skill_id}/withdraw（認証必須、出品者本人のみ。進行中の依頼があれば `409`、取り下げ後は一覧・詳細から非表示）
- POST /api/v1/ml/price-estimate
- GET /api/v1/ml/similar-products?product_id=...

FastAPIのOpenAPI自動生成を活用する。入力項目/エラー形式は実装前にFE/BEで合意する。

フロントエンド連携時の入出力、認証、エラー例は [API 契約書](API_CONTRACT.md) を参照。

スキル出品・依頼、出品者による商品編集、ユーザー別お気に入りを追加する。スキルはモノの購入と別に状態を管理し、決済と価格予測は行わない。

### 大学選択と取引のデモ要件

- 一般ユーザーは初回に大学を保存し、同じ大学と開発者の全大学向け出品だけを閲覧・依頼できる。これは大学選択による絞り込み。学生・教職員資格や大学メールの本人確認は行わない。
- サーバーが検証済み Firebase ID トークンのメールを、サーバー設定で管理する指定の開発者 A・B の許可リストと照合する。メール確認の状態は判定に使わない。通常ユーザー同士の取引は同じ大学に限り、開発者は大学をまたいで出品・購入できる。FE は `GET /api/v1/me/university` の結果を使用する。
- 手渡しは大学別の「地点1」〜「地点5」と14日以内の30分枠を両者が選択し、一致してから模擬決済する。時刻はUTCで比較しJSTで表示する。開発者が参加する取引も含め、双方が出品大学の地点だけを選択する。取引応答の `listing_university_id` と取引IDを使って地点を取得する。大学未割当の出品では手渡しを承認できない。
- ボックスは模擬決済後に出品者が投入を記録する。配送は模擬決済後に出品者が模擬手配・進行を記録する。全方式で購入者本人が受取確認するまで完了にしない。出品者は承認前に拒否でき、購入者は模擬決済前に取消できる。
- DM はモノ・スキルとも認可済みの取引参加者だけが読み書きし、既読を管理する。DM、待ち合わせの選択・合意、模擬決済、ボックス投入、配送、完了は相手に通知する。
- 販売手数料や送料の算定条件は維持する。取引 API は購入者と出品者で金額内訳を分け、通知に金額・住所・DM本文を含めない。

### 商品・模擬購入 API の実装契約

- 一覧は新しい出品順（ID の降順）の JSON 配列。売り切れも `status: "sold"` で返す。`limit` は 1〜100（既定 50）、`offset` は 0 以上（既定 0）。
- 一覧と詳細に含まれる項目は `id`、`seller_uid`、`title`、`description`、`category`、`brand`、`condition`、`price_yen`、`image_url`、`status`、`created_at`、`updated_at`。日時は UTC。ユーザーのメールアドレスと表示名は公開しない。
- 出品の必須項目は `title`（120文字まで）、`description`（4,000文字まで）、`category`（60文字まで）、`condition`（`like_new`、`good`、`fair` のいずれか）、`price_yen`（1〜2,147,483,647 の整数）。`brand`（80文字まで）と `image_url`（HTTP(S) URL）は省略または `null` 可。成功時は `201` と商品を返す。
- 購入者は対応方法から1つ以上を希望し、出品者がそのうち1つを承認し、以降は `fulfillment_status` に沿って進める。手渡し、学内ボックス、通常配送の手数料・送料と状態遷移は [API 契約書](API_CONTRACT.md#モノの模擬購入依頼) を参照。
- 出品と購入は `Authorization: Bearer <Firebase ID token>` が必須。出品者と購入者の UID は検証済みトークンから取得する。UID を含む未定義の入力項目は `422`。
- API エラーは FastAPI の `detail` を返す。未認証・無効なトークンは `401`、自己購入は `403`、商品が存在しなければ `404`、売り切れは `409`、入力エラーは `422`。Firebase のプロジェクト ID 未設定や公開鍵取得の障害時には認証が必要な操作を `503` で拒否する。

### 商品カードの危険物警告

- 出品時と商品名・説明文の変更時にBEで判定し、注意喚起のコードだけを `products.hazard_warning_code` に保存する。未検知・判定不能・サービス障害では空にして保存を続ける。既存商品を一括で再判定しない。
- FEは商品オブジェクトに `hazard_warning?: { code: "weapon_like_blade" | "damaged_battery" | "hazardous_material"; reason: string }` がある場合だけ警告を表示する。例は `{"id":43,"hazard_warning":{"code":"damaged_battery","reason":"膨張や液漏れがある電池の可能性があります。商品の状態と取り扱いを確認してください。"}}`。理由はBEの固定文言とし、一覧取得では判定しない。 商品の大学別閲覧権限を適用したうえで警告を返す。出品や購入を止める条件には使わない。
- フォームの任意チェックと商品保存時の判定は独立する。クライアントから警告を指定する項目は設けない。入出力の詳細は [API契約](API_CONTRACT.md#商品カードに表示する危険物警告) を参照。

### ML API の実装契約

- `POST /api/v1/ml/price-estimate` は `title`、`category`、`condition`、任意の `brand` を受け取る。価格帯・予測値（整数の円）、`model_version`、学習済みカテゴリに含まれるかを表す `category_seen` を返す。価格欄の名前は `estimated_price_yen`、`range_low_yen`、`range_high_yen`。
- `GET /api/v1/ml/similar-products?product_id=...` は `product_id`、`method`、`model_version`、商品一覧と同じ形式の `items` を返す。`limit` は 1〜20（既定6）。対象商品がなければ `404`。候補は対象商品を除く販売中の商品で、手法は `cluster`、`category_fallback`、`none` のいずれか。クラスタを使わない場合の `model_version` は `null`。
- 価格予測は認証不要。類似商品推薦はログインと大学選択（開発者は免除）が必要で、表示可能な出品だけを返す。学習データの出典、手法、評価の再現手順は [README](../README.md#機械学習) を参照。

## 9. デモ・品質
認証→出品→一覧/詳細→価格目安/類似商品→模擬購入をデモできること。架空ユーザー・商品だけを使う。CORSは実際のVercel originに限定。Cloud Run本番でローカル専用DBホスト名 db を使わない。追加機能より必須機能の安定動作を優先する。



## 11. 評価観点に沿った実装方針
- 技術/実装: 小さく明確なFE・BE・MLの責務分離、理解しやすいコードとデータ出典を示す。
- 完成度/UX: まず必須フローを安定させ、出品から購入まで迷わず進める。エラーや売切れ状態も分かりやすくする。
- テーマ/独創性: 学生の学用品を次の学生へ循環させる場面と、価格目安/類似商品の機械学習がどう役立つかをデモで示す。
- AI価値: 単に文章を生成するだけにしない。独自の教師ありモデルと教師なしモデルが、出品者/購入者の判断をどう助けるか説明する。
- 発表: 課題→利用者→一連の操作→2つのMLの仕組みと限界→デプロイ構成の順で説明する。実際に動くデモを中心にし、過大な性能主張をしない。

## 12. 未決事項
1. Gemini支給キーまたはUTTC管理Vertex AI認証、利用枠、UTTC請求先の確認（Gemini利用自体は必須）。
2. UTTC管理GCPプロジェクトの権限/請求先連携と既存Cloud Run/Cloud SQL資源の確認（利用自体は必須。不足資源はUTTC負担で用意）。
3. 実データで評価するためのAmazon Reviews 2023の小サンプルなどの入手方法と利用条件。現在の学習と評価には自作の架空データを使用。
4. Firebase ID tokenのCloud Run Python検証方法/権限。
5. Vercelがデプロイしているブランチ、Root Directory、production URL。
決定したらdocs/PROGRESS.mdを更新し、推測を決定済みにしない。
