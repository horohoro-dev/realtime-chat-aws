output "arn_django_secret_key" {
  value = aws_secretsmanager_secret.django_secret_key.arn
}

output "arn_cognito_client_secret" {
  value = aws_secretsmanager_secret.cognito_client_secret.arn
}
