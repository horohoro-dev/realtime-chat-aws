output "user_pool_id" {
  value = aws_cognito_user_pool.main.id
}

# ID トークンの iss と同じ値
output "issuer" {
  value = "https://${aws_cognito_user_pool.main.endpoint}"
}

# マネージドログインの URL（https://<domain_name>）
output "domain_url" {
  value = "https://${aws_cognito_user_pool_domain.main.domain}"
}

output "client_id_backend" {
  value = aws_cognito_user_pool_client.backend.id
}

output "client_secret_backend" {
  value     = aws_cognito_user_pool_client.backend.client_secret
  sensitive = true
}
