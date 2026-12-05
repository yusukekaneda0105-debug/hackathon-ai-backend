# UTTC 管理の Cloud Run・Cloud SQL 設定手順

この手順は、既存の MySQL 8.4 インスタンス上にある `marketplace` DB を使います。以下の設定は GCP の担当者が実行します。今回のローカル検証では GCP に接続していません。

## 1. 対象と入力値

Google Cloud Console の上部でプロジェクト ID を確認します。Cloud SQL の **データベース** で `marketplace` が存在することを確認し、既存のインスタンスやカリキュラム用サービスの設定変更は行いません。

| 項目 | 設定値 |
| --- | --- |
| プロジェクト ID | `uttc-c10-yusuke-kaneda-77193c` |
| リージョン | `us-central1` |
| Cloud SQL インスタンス | `uttc-c10-yusuke-mysql` |
| インスタンス接続名 | `uttc-c10-yusuke-kaneda-77193c:us-central1:uttc-c10-yusuke-mysql` |
| `MYSQL_DATABASE` | `marketplace` |
| `MYSQL_UNIX_SOCKET` | `/cloudsql/uttc-c10-yusuke-kaneda-77193c:us-central1:uttc-c10-yusuke-mysql` |
| Cloud Run サービス名の案 | `recampus-api` |
| Cloud Run Job 名の案 | `recampus-db-migrate` |
| MySQL ユーザー名の案 | サービスは `marketplace_app`、Job は `marketplace_migrator` |
| Secret Manager の名前の案 | サービスは `recampus-db-app-password`、Job は `recampus-db-migrator-password` |
| `FIREBASE_PROJECT_ID` | `uttc-c10-yusuke-kaneda-77193c`。フロントの `VITE_FIREBASE_PROJECT_ID` と一致を確認 |
| `CORS_ORIGINS` | 下の Preview オリジンをカンマ区切りで入力。利用するものだけ指定 |
| コンテナポート | `8080`。Cloud Run が `PORT` を注入 |
| Vercel の `VITE_API_BASE_URL` | デプロイ後の Cloud Run サービスの HTTPS URL。末尾に `/api/v1` は付けない |

前回確認した API 連携ブランチの Vercel Preview オリジンは次の2つです。設定前に、Vercel の対象デプロイの **Domains** と照合してください。

```text
https://hackathon-frontend-git-feat-marketplace-ap-4b2d6b-yusuke-kaneda.vercel.app
https://hackathon-frontend-cjbm1xmed-yusuke-kaneda.vercel.app
```

既存の Cloud SQL・Artifact Registry の利用可否と費用負担を UTTC 管理者と確認します。新しい Cloud SQL インスタンスはこの手順では不要です。Cloud Run の実行、イメージ保管、Secret Manager などは利用量に応じて費用が発生し得ます。 [Cloud Run の料金](https://cloud.google.com/run/pricing) · [Artifact Registry の料金](https://cloud.google.com/artifact-registry/pricing) · [Secret Manager の料金](https://cloud.google.com/secret-manager/pricing)

## 2. `marketplace` 専用の MySQL ユーザーを作る

Cloud SQL の **ユーザーを追加** で既定の組み込みユーザーを作ると、MySQL 8.4 では `cloudsqlsuperuser` が自動で付く場合があります。ここでは、管理者が MySQL に接続し、SQL の `CREATE USER` と `GRANT` で最初から権限を絞ります。アプリも Job も `root` は使いません。 [Cloud SQL の組み込みユーザーとロール](https://docs.cloud.google.com/sql/docs/mysql/create-manage-users) · [MySQL 8.4 の CREATE USER](https://dev.mysql.com/doc/refman/8.4/en/create-user.html)

1. 承認済みの MySQL 管理者として接続します。Cloud SQL Studio は `root` と空パスワードに対応していません。管理者が `root` の場合は、Cloud Shell または許可された端末で公式の Cloud SQL Auth Proxy v2 を使用します。接続権限は管理者が用意し、既存インスタンスの許可ネットワークは変更しません。プライベート IP 専用の場合は、UTTC 管理者が指定するネットワークから接続してください。 [Cloud SQL Studio の制限](https://docs.cloud.google.com/sql/docs/mysql/manage-data-using-studio#limitations) · [Auth Proxy の入手と接続](https://docs.cloud.google.com/sql/docs/mysql/connect-auth-proxy)
2. Proxy を入手した端末で次を起動します。別の端末タブで MySQL クライアントを開き、パスワードは `Enter password:` の入力欄にだけ入力します。別の管理ユーザーを利用する場合は `-u root` の名前を置き換えます。

   ```sh
   ./cloud-sql-proxy --address 127.0.0.1 --port 13307 \
     uttc-c10-yusuke-kaneda-77193c:us-central1:uttc-c10-yusuke-mysql
   ```

   ```sh
   mysql --protocol=TCP -h 127.0.0.1 -P 13307 --get-server-public-key -u root -p marketplace
   ```

3. `SELECT DATABASE();` が `marketplace` を返すことと、`SHOW TABLES;` の結果を確認します。すでに対象テーブルがある場合は、Alembic の履歴と照合してから進めます。以下のアカウント名が既に使われている場合も、既存アカウントの用途を確認してから進めます。
4. 次の `CREATE USER` を1つずつ実行します。MySQL が生成するパスワードは、その直後に自分の画面だけで確認し、次のセクションの対応する Secret Manager の **シークレット値** 欄に移します。端末の記録、画面共有、チャット、Git には貼り付けません。`cloudsqlproxy~%` は Google が案内する Proxy 経由に絞るホスト指定です。実際に使う接続経路でアカウントが選ばれることは、後述の確認で確かめます。 [Auth Proxy 専用 MySQL ユーザー](https://docs.cloud.google.com/sql/docs/mysql/connect-auth-proxy)

   ```sql
   CREATE USER 'marketplace_app'@'cloudsqlproxy~%' IDENTIFIED BY RANDOM PASSWORD;
   ```

   ```sql
   CREATE USER 'marketplace_migrator'@'cloudsqlproxy~%' IDENTIFIED BY RANDOM PASSWORD;
   ```

5. 次の権限を管理ユーザーで与えます。サービス用は読み取り・出品・購入に必要な `SELECT`、`INSERT`、`UPDATE` だけです。Job 用には現行 Alembic の初期テーブル・外部キーの作成と履歴記録に必要な権限を与えます。将来の変更で別の権限が必要になった場合は、その変更内容を管理者が確認します。 [MySQL 8.4 の権限](https://dev.mysql.com/doc/refman/8.4/en/privileges-provided.html)

   ```sql
   GRANT SELECT, INSERT, UPDATE
     ON marketplace.* TO 'marketplace_app'@'cloudsqlproxy~%';

   GRANT SELECT, INSERT, UPDATE, CREATE, REFERENCES
     ON marketplace.* TO 'marketplace_migrator'@'cloudsqlproxy~%';

   SHOW GRANTS FOR 'marketplace_app'@'cloudsqlproxy~%';
   SHOW GRANTS FOR 'marketplace_migrator'@'cloudsqlproxy~%';
   ```

   `SHOW GRANTS` で、`marketplace.*` にだけ意図した権限が付き、`cloudsqlsuperuser` や `WITH GRANT OPTION` がないことを確認します。`GRANT USAGE ON *.*` はアカウントが存在することを示す権限なしの表示です。アプリ用・Job 用それぞれで Proxy 経由でログインできることも確認します。

## 3. Secret Manager と実行サービスアカウント

1. **セキュリティ → Secret Manager → シークレットを作成** で、アプリ用と Job 用の2件を登録します。各パスワードは対応するシークレットの **シークレット値** にだけ入力し、有効なバージョン番号を控えます。
2. **IAM と管理 → サービス アカウント** で、UTTC が承認した専用の実行 ID をサービス用・Job 用に選びます。DB に接続する実行 ID には `Cloud SQL Client (roles/cloudsql.client)` が必要です。
3. 各シークレットの **権限** で、対応する実行 ID にだけ `Secret Manager Secret Accessor (roles/secretmanager.secretAccessor)` を付けます。Cloud Run の **変数とシークレット** では、平文の環境変数欄ではなく **シークレットを参照** を使い、名前を `MYSQL_PASSWORD` にします。値には対応するシークレットの番号付きバージョンを選びます。 [サービスのシークレット設定](https://docs.cloud.google.com/run/docs/configuring/services/secrets) · [Job のシークレット設定](https://docs.cloud.google.com/run/docs/configuring/jobs/secrets)

## 4. 同じイメージでマイグレーションと API 起動

1. ビルドと push の費用・権限を確認します。既存の承認済みリポジトリ `cloud-run-source-deploy` を使う場合は、Docker と Google Cloud CLI がある端末で、バックエンドの `feat/marketplace-ml` の対象コミットを確認してから以下を実行します。`git archive` はコミットされた内容だけを送ります。確認コマンドに表示された先頭のダイジェストを使い、Job とサービスには同じ `…/recampus-api@sha256:…` を指定します。 [Artifact Registry の Docker 手順](https://docs.cloud.google.com/artifact-registry/docs/docker/pushing-and-pulling)

   ```sh
   git status --short --branch
   git log -1 --oneline
   gcloud auth configure-docker us-central1-docker.pkg.dev
   IMAGE="us-central1-docker.pkg.dev/uttc-c10-yusuke-kaneda-77193c/cloud-run-source-deploy/recampus-api:$(git rev-parse --short HEAD)"
   git archive HEAD | docker buildx build --platform linux/amd64 --tag "$IMAGE" --push -
   docker buildx imagetools inspect "$IMAGE"
   ```

2. **Cloud Run → ジョブ → コンテナをデプロイ** で、Job を作ります。コンテナのコマンドは `alembic`、引数は `upgrade` と `head` を別々の項目に設定します。タスク数は1、再試行回数は0に設定します。**Cloud SQL 接続** で対象インスタンスを追加し、Job 用 ID、`MYSQL_DATABASE`、`MYSQL_UNIX_SOCKET`、Job 用の `MYSQL_USER` と `MYSQL_PASSWORD` を設定して、一度実行します。 [Cloud Run Job の作成](https://docs.cloud.google.com/run/docs/create-jobs)
3. 将来この版をデプロイする際は、Job の成功後に `marketplace.alembic_version` の `version_num` が `0002_skills_and_favorites` であることを確認します。お気に入り解除のため、アプリ用ユーザーには `marketplace.product_favorites` テーブルに限定した `DELETE` 権限も必要です。最初の実行が失敗した場合は、既に作られたテーブルと履歴を調べてから再実行します。MySQL の DDL は途中まで反映されることがあります。この移行はローカル MySQL で検証し、Cloud SQL への適用は行っていません。
4. **Cloud Run → サービス → コンテナをデプロイ** で、同じイメージの専用サービスを作ります。コンテナポートは `8080` で、コマンドと引数は空欄にして Dockerfile の既定を使います。実行環境は第2世代を選びます。サービス用 ID、Cloud SQL 接続、表の環境変数、サービス用の `MYSQL_USER` とシークレットを設定します。Unix ソケット方式では `MYSQL_HOST`、`MYSQL_PORT`、`MYSQL_ROOT_PASSWORD` の入力は不要です。Cloud Run の Secret Manager へのアクセス権と、MySQL 内の権限は別々に確認します。 [Cloud Run のコンテナ要件](https://docs.cloud.google.com/run/docs/container-contract) · [Cloud SQL 接続](https://docs.cloud.google.com/sql/docs/mysql/connect-run)
5. Vercel Preview のブラウザから直接呼ぶ場合は、UTTC が許可した範囲で Cloud Run の HTTP 呼び出しを公開します。Firebase 認証はアプリの出品・購入に対する認証です。Cloud Run の IAM 認証が必須の構成で Firebase ID トークンをそのまま送ると Cloud Run 側で拒否されるので、その場合は承認済みの中継が必要です。CORS はブラウザ向け設定で、API の認証を代替しません。 [Cloud Run の公開アクセス](https://docs.cloud.google.com/run/docs/authenticating/public)

## 5. Cloud Run と Vercel Preview で確認する

1. サービスの URL で `GET /health` と `GET /api/v1/products` が `200` になることを確認します。前者はコンテナの起動、後者は DB 接続とテーブルを確認します。空の `marketplace` なら一覧は `[]` です。
2. 許可した Preview オリジンで出品の `OPTIONS` を送り、`Access-Control-Allow-Origin` と `Authorization` の許可を確認します。[README のコマンド](../README.md#cors-の設定) の URL とオリジンを置き換えて使えます。
3. Vercel の **Preview** 環境だけに `VITE_API_BASE_URL` を設定します。Vite の値はビルドに取り込まれるため、その Preview を新しい値でビルドします。デモ用 Firebase ユーザーでログインし、出品、自分以外の商品の模擬購入、価格目安、類似商品を確認します。Firebase の署名検証には Google の公開鍵への HTTPS 接続が必要です。Firebase Admin の秘密鍵は不要です。 [Firebase ID トークン検証](https://firebase.google.com/docs/auth/admin/verify-id-tokens) · [Vercel の環境変数](https://vercel.com/docs/environment-variables)
