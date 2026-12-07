output "arn_ecs_api" {
  value = aws_cloudwatch_log_group.ecs_api.arn
}

output "arn_ecs_db_migrator" {
  value = aws_cloudwatch_log_group.ecs_db_migrator.arn
}

# ecs_compress_video_enabled が false のときは null
output "arn_ecs_compress_video" {
  value = try(aws_cloudwatch_log_group.ecs_compress_video[0].arn, null)
}

# キーは Lambda の関数の名前
output "arns_lambda" {
  value = { for name, group in aws_cloudwatch_log_group.lambda : name => group.arn }
}
