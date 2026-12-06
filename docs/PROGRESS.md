# Current progress

更新日: 2026-12-06

## 決定済み
- 個人開発、UTTC AIコース。
- コンセプト: 学生向け学用品・PC周辺機器のリユースフリマ。
- 教師あり: 中古価格目安の予測。
- 教師なし: 商品類似グループのクラスタリング。
- フォーム締切: 12/9(水) 23:59 JST。
- Cloud Run、Cloud SQL、Gemini APIの利用は必須。Google Cloud/Geminiの費用はUTTC管理プロジェクト・請求先で負担し、個人負担を発生させない。
- 詳細仕様はAGENTS.md、docs/PROJECT_SPEC.md、docs/WORK_PLAN.mdを参照。

## GitHubで確認した状態（2026-12-03時点）
- FE [hackathon-frontend](https://github.com/yusukekaneda0105-debug/hackathon-frontend), main, public: React + TypeScript + Vite。ソースにFirebase Auth、投稿/feed UI、WebSocket連携がある。フリマ機能はこれから。Vercel設定/公開URLはGitHubから未確認。
- BE [hackathon-ai-backend](https://github.com/yusukekaneda0105-debug/hackathon-ai-backend), main, public: 2026-12-01 initial commit後、READMEのみ。API/DB/MLは未実装。
- Curriculum [PR #14](https://github.com/UTokyo-Tech-Club/curriculum_10_yusuke-kaneda/pull/14): Firebase認証課題のopen PR。ハッカソンのアプリコードとは別。
- ユーザーは以前、Firebaseメール/パスワード認証とFirebase Console上でユーザーが見えることを確認したと報告。ハッカソンFE/BE統合は未確認。

## 次に確認
- VS Codeで開くFE/BEフォルダとローカルGit状態。
- Vercel production URL、連携ブランチ、Root Directory、Build status。
- UTTC管理GCPプロジェクトの権限/請求先連携、既存Cloud Run/Cloud SQLの有無を確認。必須のため不足資源はUTTC負担内で用意する。
- Gemini API利用は必須。UTTC支給キーまたはUTTC管理Vertex AI認証とクォータを確認。個人キー/個人課金は使わない。
- 商品価格付きデータの小さいサンプルと利用条件。

## 作業ブランチ（2026-12-03、未マージ）
- BE: feat/api-skeleton に FastAPI health endpoint、Dockerfile、依存関係、環境変数例を追加。ローカル実行/Cloud Runデプロイは未確認。
- FE: feat/marketplace-shell にサンプル商品一覧、検索/カテゴリ絞り込み、商品詳細モーダルのUIを追加。API/認証/購入との接続は未実装。ビルド未確認。
- どちらもmainにマージしておらず、デプロイもしていない。最初にローカルでbranchを確認し、未コミット変更を保持したままレビュー/ビルドすること。

## ローカル起動確認（2026-12-03）
- FE: ユーザーが npm install と npm run dev を実行し、Viteが http://localhost:5173 で起動、画面表示を確認。
- BE branch feat/api-skeleton: ユーザーが Docker build に成功し、コンテナ内でUvicornが8080番ポート起動。GET /healthで {"status":"ok"} の表示を確認。
- 確認範囲はローカルのみ。Cloud Run/Vercel公開、DB接続、FE→BE接続は未確認。
- npm install時に依存パッケージ脆弱性の監査表示あり。npm audit fix --forceは未実行。

- FE branch feat/marketplace-shell: ユーザーが 2026-12-03 に npm run build を実行し、TypeScript/Vite production build 成功（31 modules, exit success）。Lintは未確認。

- FE branch feat/marketplace-shell: ユーザーが 2026-12-03 に npm run lint を実行。全体では 103 errors / 13 warnings で失敗。報告された対象は旧feed/tweet/editor/upload/Firebase/WebSocketコード。新しい src/App.tsx / src/main.tsx は出力に含まれていない。旧コード全体のlint修正はMVP必須ではなく、現在は機能実装優先。

## ML・Gemini実装状況（2026-12-06）
- MLの学習・評価には20商品・60件の自作の架空データを使用。実データでの精度と推薦の有用性は未確認。
- 商品APIと初期DBマイグレーションはPR #2でmainに統合済み。
- 価格目安、類似商品、Vertex AI経由のGemini商品説明生成は実装済み。スキルAPI・お気に入り・商品編集はPR #4で確認中。
- Cloud Runには商品・ML・Gemini APIが稼働中。スキルAPIのDBマイグレーションとCloud Run更新は未実施。
