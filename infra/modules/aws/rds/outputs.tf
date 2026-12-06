# ホスト名とポートを含む（例：<ホスト名>:5432）
output "endpoint" {
  value = aws_db_instance.main.endpoint
}

output "arn" {
  value = aws_db_instance.main.arn
}

output "identifier" {
  value = aws_db_instance.main.identifier
}

output "address" {
  value = aws_db_instance.main.address
}

output "port" {
  value = aws_db_instance.main.port
}

output "db_name" {
  value = aws_db_instance.main.db_name
}

# シークレットの値は {"username": ..., "password": ...} の JSON
output "master_user_secret_arn" {
  value = aws_db_instance.main.master_user_secret[0].secret_arn
}

# IAM 認証の権限（rds-db:connect）の ARN に入る、インスタンスの ID（db-XXXX）
output "resource_id" {
  value = aws_db_instance.main.resource_id
}
