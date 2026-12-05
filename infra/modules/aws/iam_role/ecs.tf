locals {
  ecs_enabled = var.ecs != null
}

/************************************************************
ECSのタスクの実行ロール（ECSがイメージの取得、ログの書き込み、シークレットの読み取りに使う）
************************************************************/
resource "aws_iam_role" "ecs_task_execution" {
  count       = local.ecs_enabled ? 1 : 0
  name        = "rc-ecs-task-execution-${var.env}"
  description = "Allows ECS to pull images, write logs and read the task secrets."
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action    = "sts:AssumeRole"
        Effect    = "Allow"
        Principal = { Service = "ecs-tasks.amazonaws.com" }
      }
    ]
  })
}

# ecr:GetAuthorizationToken は、リソースを指定できない
#trivy:ignore:AWS-0057
resource "aws_iam_role_policy" "ecs_task_execution_pull_and_log" {
  count = local.ecs_enabled ? 1 : 0
  name  = "pull-images-and-write-logs"
  role  = aws_iam_role.ecs_task_execution[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "EcrLogin"
        Effect   = "Allow"
        Action   = "ecr:GetAuthorizationToken"
        Resource = "*"
      },
      {
        Sid      = "PullImages"
        Effect   = "Allow"
        Action   = ["ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]
        Resource = var.ecs.ecr_repository_arns
      },
      {
        Sid      = "WriteLogs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = [for arn in var.ecs.log_group_arns : "${trimsuffix(arn, ":*")}:*"]
      },
    ]
  })
}

resource "aws_iam_role_policy" "ecs_task_execution_secrets" {
  count = local.ecs_enabled ? 1 : 0
  name  = "read-task-secrets"
  role  = aws_iam_role.ecs_task_execution[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = "secretsmanager:GetSecretValue"
        Resource = var.ecs.task_secret_arns
      }
    ]
  })
}

/************************************************************
APIのECSタスクロール（アプリがAWSを呼ぶときの権限）
************************************************************/
resource "aws_iam_role" "ecs_task_api" {
  count       = local.ecs_enabled ? 1 : 0
  name        = "rc-api-task-${var.env}"
  description = "Task role for the API. Allows ECS Exec and IAM authentication to the database."
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action    = "sts:AssumeRole"
        Effect    = "Allow"
        Principal = { Service = "ecs-tasks.amazonaws.com" }
      }
    ]
  })
}

# ECS Exec が使う ssmmessages の操作は、リソースを指定できない
#trivy:ignore:AWS-0057
resource "aws_iam_role_policy" "ecs_task_api_exec" {
  count = local.ecs_enabled ? 1 : 0
  name  = "ecs-exec"
  role  = aws_iam_role.ecs_task_api[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "ssmmessages:CreateControlChannel",
          "ssmmessages:CreateDataChannel",
          "ssmmessages:OpenControlChannel",
          "ssmmessages:OpenDataChannel",
        ]
        Resource = "*"
      }
    ]
  })
}

resource "aws_iam_role_policy" "ecs_task_api_db_connect" {
  count = local.ecs_enabled && length(try(var.ecs.api_db_users, [])) > 0 ? 1 : 0
  name  = "rds-iam-auth"
  role  = aws_iam_role.ecs_task_api[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = "rds-db:connect"
        Resource = [
          for user in var.ecs.api_db_users :
          "arn:aws:rds-db:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:dbuser:${user.resource_id}/${user.username}"
        ]
      }
    ]
  })
}
