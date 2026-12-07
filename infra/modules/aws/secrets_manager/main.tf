/************************************************************
Django の SECRET_KEY
************************************************************/
# 値は apply のときに作り、write-only の引数で渡すので、Terraform の state にもコードにも残らない。
# 作り直すときは secret_string_wo_version を1つ上げる
ephemeral "random_password" "django_secret_key" {
  length  = 64
  special = false
}

resource "aws_secretsmanager_secret" "django_secret_key" {
  name        = "realtime-chat/${var.env}/backend/django-secret-key"
  description = "Django SECRET_KEY for the backend"
}

resource "aws_secretsmanager_secret_version" "django_secret_key" {
  secret_id                = aws_secretsmanager_secret.django_secret_key.id
  secret_string_wo         = ephemeral.random_password.django_secret_key.result
  secret_string_wo_version = 1
}

/************************************************************
Cognito のアプリのクライアントシークレット
************************************************************/
# 値は Cognito が作り、aws_cognito_user_pool_client の属性として Terraform の state に入る。
# secret_string で書くので、plan の refresh で値を読む。plan のロールに GetSecretValue が要る
# （iam_role の hcp_plan_readable_secret_arns）
resource "aws_secretsmanager_secret" "cognito_client_secret" {
  name        = "realtime-chat/${var.env}/backend/cognito-client-secret"
  description = "Cognito app client secret for the backend"
}

resource "aws_secretsmanager_secret_version" "cognito_client_secret" {
  secret_id     = aws_secretsmanager_secret.cognito_client_secret.id
  secret_string = var.cognito_client_secret
}

/************************************************************
API の内部向けの入口（/api/internal/）のトークン
************************************************************/
# 結果を知らせる Lambda がヘッダー X-Internal-Token で送り、API がタスクの環境変数で受けて比べる。
# Lambda は値を JSON として読まないので、文字列のまま置く。
# 値は apply のときに作り、write-only の引数で渡すので、Terraform の state にもコードにも残らない。
# 作り直すときは secret_string_wo_version を1つ上げる。API のタスクは起動のときに値を読むので、作り直した後に API をデプロイし直す。
# 結果を知らせる Lambda も、実行環境が続く間は前の値を使い続ける
ephemeral "random_password" "internal_token" {
  count   = var.internal_token_enabled ? 1 : 0
  length  = 64
  special = false
}

resource "aws_secretsmanager_secret" "internal_token" {
  count       = var.internal_token_enabled ? 1 : 0
  name        = "realtime-chat/${var.env}/backend/internal-token"
  description = "Token for the internal API of the backend"
}

resource "aws_secretsmanager_secret_version" "internal_token" {
  count                    = var.internal_token_enabled ? 1 : 0
  secret_id                = aws_secretsmanager_secret.internal_token[0].id
  secret_string_wo         = ephemeral.random_password.internal_token[0].result
  secret_string_wo_version = 1
}
