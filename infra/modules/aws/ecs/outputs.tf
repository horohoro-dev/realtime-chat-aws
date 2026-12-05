output "cluster_arn" {
  value = aws_ecs_cluster.main.arn
}

output "cluster_name" {
  value = aws_ecs_cluster.main.name
}

output "task_execution_role_arn" {
  value = aws_iam_role.task_execution.arn
}

output "backend_task_role_arn" {
  value = aws_iam_role.backend_task.arn
}

output "log_group_arns" {
  value = [aws_cloudwatch_log_group.backend.arn, aws_cloudwatch_log_group.db_migrator.arn]
}

# ecspresso が読む値を置いた Parameter Store のパス
output "ssm_parameter_prefix" {
  value = local.ssm_prefix
}
