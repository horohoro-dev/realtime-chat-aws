locals {
  ecs_enabled = var.ecs != null
}

/************************************************************
ECSのタスクの実行ロール（ECSがイメージの取得、ログの書き込み、シークレットの読み取りに使う）
************************************************************/
resource "aws_iam_role" "ecs_task_execution" {
  count       = local.ecs_enabled ? 1 : 0
  name        = "rc-ecs-task-execution-${var.env}"
  description = "Allows ECS to pull images, write logs and read the backend secrets."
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

resource "aws_iam_role_policy_attachment" "ecs_task_execution" {
  for_each = local.ecs_enabled ? {
    ecs_task_execution_role_policy = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
  } : {}

  role       = aws_iam_role.ecs_task_execution[0].name
  policy_arn = each.value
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
バックエンドのECSタスクロール（アプリがAWSを呼ぶときの権限）
************************************************************/
resource "aws_iam_role" "ecs_task_backend" {
  count       = local.ecs_enabled ? 1 : 0
  name        = "rc-backend-task-${var.env}"
  description = "Task role for the backend. Allows ECS Exec."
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
resource "aws_iam_role_policy" "ecs_task_backend_exec" {
  count = local.ecs_enabled ? 1 : 0
  name  = "ecs-exec"
  role  = aws_iam_role.ecs_task_backend[0].id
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
