/************************************************************
利用者のプール
************************************************************/
# マネージドログインは Essentials 以上のプランで使える
resource "aws_cognito_user_pool" "main" {
  name                = "rc-${var.env}"
  user_pool_tier      = "ESSENTIALS"
  deletion_protection = var.deletion_protection ? "ACTIVE" : "INACTIVE"

  # サインインの名前はメールアドレス。登録の後に、確認コードで確かめる
  username_attributes      = ["email"]
  auto_verified_attributes = ["email"]

  verification_message_template {
    default_email_option = "CONFIRM_WITH_CODE"
  }

  # サインインはパスワードだけ。MFA は使わない
  sign_in_policy {
    allowed_first_auth_factors = ["PASSWORD"]
  }
  mfa_configuration = "OFF"

  username_configuration {
    case_sensitive = false
  }

  admin_create_user_config {
    allow_admin_create_user_only = false
  }

  # 送れる数に上限がある、Cognito の既定の送り方
  email_configuration {
    email_sending_account = "COGNITO_DEFAULT"
  }

  # Cognito の既定の値と同じ
  password_policy {
    minimum_length                   = 8
    require_lowercase                = true
    require_uppercase                = true
    require_numbers                  = true
    require_symbols                  = true
    temporary_password_validity_days = 7
  }

  account_recovery_setting {
    recovery_mechanism {
      name     = "verified_email"
      priority = 1
    }
  }

  # 新しいメールアドレスは、確かめ終わるまで古いものを使い続ける
  user_attribute_update_settings {
    attributes_require_verification_before_update = ["email"]
  }

  tags = {
    Name = "rc-${var.env}"
  }
}

/************************************************************
マネージドログインのドメイン
************************************************************/
# 親のドメイン（domain_name の最初のラベルを除いたもの）に A レコードが要る
resource "aws_cognito_user_pool_domain" "main" {
  domain                = var.domain_name
  certificate_arn       = var.certificate_arn
  user_pool_id          = aws_cognito_user_pool.main.id
  managed_login_version = 2
}

resource "aws_route53_record" "domain" {
  zone_id = var.zone_id
  name    = var.domain_name
  type    = "A"

  alias {
    name                   = aws_cognito_user_pool_domain.main.cloudfront_distribution
    zone_id                = aws_cognito_user_pool_domain.main.cloudfront_distribution_zone_id
    evaluate_target_health = false
  }
}

/************************************************************
Django のアプリのクライアント
************************************************************/
# Django がサーバー側で、クライアントシークレットを使って認可コードをトークンに換える
resource "aws_cognito_user_pool_client" "backend" {
  name         = "rc-backend-${var.env}"
  user_pool_id = aws_cognito_user_pool.main.id

  generate_secret                      = true
  allowed_oauth_flows_user_pool_client = true
  allowed_oauth_flows                  = ["code"]
  allowed_oauth_scopes                 = ["openid", "email"]
  supported_identity_providers         = ["COGNITO"]
  callback_urls                        = var.callback_urls
  logout_urls                          = var.logout_urls

  # Django が使うのは sub とメールアドレスだけ。登録の画面でメールアドレスを入れるので、書き込みにも要る
  read_attributes  = ["email", "email_verified"]
  write_attributes = ["email"]

  explicit_auth_flows           = ["ALLOW_REFRESH_TOKEN_AUTH"]
  prevent_user_existence_errors = "ENABLED"
  enable_token_revocation       = true

  # Cognito の既定の値と同じ。ID トークンはログインのときに1回確かめるだけで、
  # ログインの状態は Django のセッションで保つ
  auth_session_validity  = 3
  access_token_validity  = 60
  id_token_validity      = 60
  refresh_token_validity = 30

  token_validity_units {
    access_token  = "minutes"
    id_token      = "minutes"
    refresh_token = "days"
  }
}

# マネージドログインの画面の見た目（スタイル）。Cognito が用意する既定の値を使う。
# スタイルはクライアントごとに1つで、付け替えはできない（消してから作り直す）
resource "aws_cognito_managed_login_branding" "backend" {
  user_pool_id                = aws_cognito_user_pool.main.id
  client_id                   = aws_cognito_user_pool_client.backend.id
  use_cognito_provided_values = true
}
