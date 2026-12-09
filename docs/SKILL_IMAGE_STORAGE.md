# スキル画像の Storage ルール案

バックエンドは `skill-photos/{uid}/{fileName}` 形式のパスを保存します。フロントエンドの `firebase.storage.rules` は現在、商品用の `product-photos` だけを扱います。スキル画像向けに以下のブロックを同じ `match /b/{bucket}/o` 内へ追加する案です。商品用ルールの変更はありません。この差分は未適用です。

```diff
+  match /skill-photos/{uid}/{fileName} {
+   allow get: if request.auth != null;
+   allow create: if request.auth != null && request.auth.uid == uid
+     && fileName.matches('[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}[.](jpg|png|webp)')
+     && request.resource.size < 5 * 1024 * 1024
+     && request.resource.contentType.matches('image/(jpeg|png|webp)');
+  }
```

- 認証済みユーザーの個別取得と、本人の新規アップロードだけを許可します。一覧取得・上書き・削除は許可しない案です。画像を置換するときは新しい UUID を使います。MIME タイプの申告値とファイルサイズはルールで確認し、画像の中身の検査はこの案に含めません。
- 取得する FE は同じバケットで `getBlob(ref(storage, image_path))` など認証付きの取得を使い、表示にはブラウザ内のオブジェクト URL を使います。`getDownloadURL` で発行する共有トークン付き URL を保存・配布する方式は採用しません。ブラウザで直接取得できるかは対象バケットの CORS 設定も含めて要確認です。
- 匿名ユーザーのスキル一覧には画像なしの表示を使えます。画像のパス自体は一覧・詳細 API に含まれます。この案に大学所属による閲覧制限はありません。
- 本番で写真を有効にする前に、最終的な閲覧方針と現行のバケット設定を確認し、ルール差分の承認・反映と、本人アップロード・他人の書き込み拒否・匿名取得拒否を検証してください。既存画像と孤立ファイルの削除方法は要確認です。
