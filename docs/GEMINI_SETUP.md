# Gemini / Vertex AI 設定手順

この機能は出品フォームの入力を使って日本語の商品説明の下書きを生成します。フロントエンドはCloud Run APIを呼び、Cloud RunからVertex AI経由でGeminiを利用します。APIキーやサービスアカウント鍵をフロントエンド、Vercel、GitHubに保存しません。

## Google Cloud側

1. 対象プロジェクトで Vertex AI API を有効にします。
2. Cloud Run の `recampus-api` に設定されている実行サービスアカウントを確認します。
3. **そのサービスアカウント**に `Agent Platform User`（`roles/aiplatform.user`）を付与します。Cloud Runの実行サービスアカウントでは Application Default Credentials が使われます。
4. Cloud Runサービスに以下の環境変数を設定し、新しいリビジョンをデプロイします。

| 変数 | 値 |
| --- | --- |
| `GEMINI_PROJECT_ID` | UTTCプロジェクトID `uttc-c10-yusuke-kaneda-77193c` |
| `GEMINI_LOCATION` | `global`（Gemini 3.5 Flash-Lite のグローバルエンドポイント） |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` |

Geminiのモデル呼び出しは、Cloud Runサービスに接続されたGoogle Cloudプロジェクトの利用として記録されます。利用量に応じた料金が発生する可能性があります。請求はそのプロジェクトに紐づいた請求先に計上されるため、個人用のAPIキーは使いません。

## API

- `POST /api/v1/ai/generate-description`
- Firebase IDトークンによる認証が必要です。
- 入力: `title`、`category`、`condition`、任意の `brand`、`notes`
- 出力: `description`、`model`
- Geminiの設定不足や呼び出し失敗時: `503`

商品情報にない仕様・状態・付属品などを生成しないよう指示しています。それでも生成内容の正確性を保証できないため、出品者が内容を確認・編集してから出品する画面にしています。

## ローカル確認

ローカルから試す場合は、Google Cloud CLIで対象UTTCプロジェクトにログインし、Application Default Credentialsを設定します。Cloud Runではサービスに割り当てた実行サービスアカウントを使います。サービスアカウント鍵ファイルを作成・コミットする必要はありません。
