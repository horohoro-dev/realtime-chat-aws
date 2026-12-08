output "arn_ecs_api" {
  value = aws_cloudwatch_log_group.ecs_api.arn
}

output "arn_ecs_db_migrator" {
  value = aws_cloudwatch_log_group.ecs_db_migrator.arn
}

# キーは Lambda の関数の名前
output "arns_lambda" {
  value = { for name, group in aws_cloudwatch_log_group.lambda : name => group.arn }
}
