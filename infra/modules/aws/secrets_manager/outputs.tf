output "arn_django_secret_key" {
  value = aws_secretsmanager_secret.django_secret_key.arn
}
