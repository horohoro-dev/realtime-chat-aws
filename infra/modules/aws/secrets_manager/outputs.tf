output "arn_django_secret_key" {
  value = aws_secretsmanager_secret.django_secret_key.arn
}

output "arn_cognito_client_secret" {
  value = aws_secretsmanager_secret.cognito_client_secret.arn
}

# internal_token_enabled が false のときは null
output "arn_internal_token" {
  value = try(aws_secretsmanager_secret.internal_token[0].arn, null)
}
