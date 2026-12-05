output "arn_ecs_backend" {
  value = aws_cloudwatch_log_group.ecs_backend.arn
}

output "arn_ecs_db_migrator" {
  value = aws_cloudwatch_log_group.ecs_db_migrator.arn
}
