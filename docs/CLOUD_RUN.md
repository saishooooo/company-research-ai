# Cloud Runの反映と動作確認

## 対象を確認する

Google Cloudのコンソールで、Cloud Runの「ジョブ」から DB接続を確認するジョブがあるプロジェクトを探します。このジョブはDB確認用です。アプリの反映先は「サービス」の一覧で確認します。

- プロジェクトID、リージョン、既存サービスのURL、接続先Cloud SQL、イメージ履歴を照合します。サービスを特定できなければ新規に作成しません。
- Cloud Buildなどで既に自動反映された場合は、ビルドのコミットとトラフィックを確認し、同じ版の二重デプロイを避けます。
- 変更前のトラフィック配分とリビジョンを記録します。既存の実行アカウント、認証、Secret Manager参照、Cloud SQL接続設定を維持します。秘密値の取り出しやDBの移行は不要です。

## ソースから手動反映する場合

以下は単一リビジョンに100%を配信中で、既存のソースビルド環境を使う場合のBashの例です。CIを通過したmainのコミットを指定し、クリーンな作業ディレクトリで実行します。実行にはGoogle Cloudのビルド・デプロイ権限が必要で、ビルドとホスティングには費用がかかる場合があります。

```bash
set -euo pipefail
: "${PROJECT:?既存のプロジェクトID}" "${SERVICE:?既存サービス名}" "${REGION:?リージョン}" "${COMMIT:?検証済みの完全なコミットSHA}"
opts=(--project="$PROJECT" --region="$REGION")
git fetch origin main
test "$(git rev-parse origin/main)" = "$COMMIT"
gcloud run services describe "$SERVICE" "${opts[@]}" --format='yaml(status.url,status.traffic)'
```

対象と現在配信中のリビジョンを照合したら、`PREVIOUS` に配信中の名前を指定します。ソースはGitに記録されたファイルだけを別の場所に展開します。

```bash
: "${PREVIOUS:?変更前の配信リビジョン名}"
work=$(mktemp -d)
git archive "$COMMIT" | tar -x -C "$work"
suffix="r${COMMIT:0:10}"
gcloud run deploy "$SERVICE" "${opts[@]}" --source="$work" --no-traffic --revision-suffix="$suffix"
NEW="$SERVICE-$suffix"
gcloud run revisions describe "$NEW" "${opts[@]}" --format='yaml(metadata.name,status.conditions,status.imageDigest)'
```

新リビジョンがReadyで、イメージが今回のビルドと一致し、設定も維持されていることを確認します。同じ接尾辞が使用済みなら既存ビルドを確認します。自動的に最新版へ配信する設定は `--no-traffic` で変わるため、元の運用方針と照合します。

```bash
gcloud run services update-traffic "$SERVICE" "${opts[@]}" --to-revisions="$NEW=100"
gcloud run services describe "$SERVICE" "${opts[@]}" --format='yaml(status.url,status.traffic)'
```

## 反映後の確認

1. 既存URLで `/_stcore/health` の応答とログイン画面を確認します。非公開サービスでは認証済み経路を使います。
2. 許可済みアカウントでログインし、公式URLで1件分析します。Geminiの利用料が発生し、履歴に記録されます。
3. 取得状況、引用、番号付き出典と取得本文を確認します。スマートフォンでも入力と再入力の操作を試します。
4. 管理者の利用履歴で会社・結果を照合し、対象リビジョンのログで起動・DBのエラーがないことを確認します。必要に応じて[DB確認手順](CLOUD_SQL_OPERATIONS.md)を参照してください。
5. 異常があれば、変更前の配信先に戻し、同じURLで再確認します。

```bash
gcloud run services update-traffic "$SERVICE" "${opts[@]}" --to-revisions="$PREVIOUS=100"
```

複数のリビジョンに分けて配信していた場合は、記録した元の配分を復元します。確認結果には日時、コミット、リビジョン、検査項目と成否を残し、プロジェクト固有の設定や個人情報は公開しません。

Google Cloudの公式資料　[ソースからデプロイ](https://docs.cloud.google.com/run/docs/deploying-source-code) ／ [段階的な反映とロールバック](https://docs.cloud.google.com/run/docs/rollouts-rollbacks-traffic-migration)
