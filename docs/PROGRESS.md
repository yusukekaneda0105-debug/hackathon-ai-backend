# Current progress

更新日: 2026-12-03

## 決定済み
- 個人開発、UTTC AIコース。
- コンセプト: 学生向け学用品・PC周辺機器のリユースフリマ。
- 教師あり: 中古価格目安の予測。
- 教師なし: 商品類似グループのクラスタリング。
- ML の学習・評価には20商品・60件の自作の架空データを使用する。Gemini 連携は Vertex AI の利用設定が整うまで保留。
- フォーム締切: 12/9(水) 23:59 JST。
- 詳細仕様はAGENTS.md、docs/PROJECT_SPEC.md、docs/WORK_PLAN.mdを参照。

## GitHubで確認した状態
- FE [hackathon-frontend](https://github.com/yusukekaneda0105-debug/hackathon-frontend), main, public: React + TypeScript + Vite。ソースにFirebase Auth、投稿/feed UI、WebSocket連携がある。フリマ機能はこれから。Vercel設定/公開URLはGitHubから未確認。
- BE [hackathon-ai-backend](https://github.com/yusukekaneda0105-debug/hackathon-ai-backend), main, public: 2026-12-01 initial commit後、READMEのみ。API/DB/MLは未実装。
- Curriculum [PR #14](https://github.com/UTokyo-Tech-Club/curriculum_10_yusuke-kaneda/pull/14): Firebase認証課題のopen PR。ハッカソンのアプリコードとは別。
- ユーザーは以前、Firebaseメール/パスワード認証とFirebase Console上でユーザーが見えることを確認したと報告。ハッカソンFE/BE統合は未確認。

## 次に確認
- VS Codeで開くFE/BEフォルダとローカルGit状態。
- Vercel production URL、連携ブランチ、Root Directory、Build status。
- GCPの既存Cloud Run/Cloud SQL資源と費用負担。個人課金なしを確認。
- Gemini APIの支給有無、料金負担、要件上の扱い。
- 商品価格付きデータの小さいサンプルと利用条件。
