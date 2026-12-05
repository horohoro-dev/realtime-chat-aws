# ECS のタスク定義とサービスは、ecspresso（deploy/ecspresso/）で作り、デプロイのたびに更新する。
# ここでは、それらが使う土台（クラスター、SG、IAM ロール、ログ、シークレット）を作り、
# ecspresso が読む値を Parameter Store の /realtime-chat/<env>/ecspresso/ の下に置く

locals {
  ssm_prefix = "/realtime-chat/${var.env}/ecspresso"
}

/************************************************************
クラスター
************************************************************/
resource "aws_ecs_cluster" "main" {
  name = "rc-${var.env}"

  tags = {
    Name = "rc-${var.env}"
  }
}

resource "aws_ecs_cluster_capacity_providers" "main" {
  cluster_name       = aws_ecs_cluster.main.name
  capacity_providers = ["FARGATE", "FARGATE_SPOT"]
}

/************************************************************
バックエンドのタスクのSG
************************************************************/
resource "aws_security_group" "backend" {
  name        = "rc-backend-${var.env}"
  description = "Backend ECS tasks"
  vpc_id      = var.vpc_id

  tags = {
    Name = "rc-backend-${var.env}"
  }
}

resource "aws_vpc_security_group_ingress_rule" "backend_from_alb" {
  security_group_id            = aws_security_group.backend.id
  description                  = "HTTP from ALB"
  referenced_security_group_id = var.alb_security_group_id
  ip_protocol                  = "tcp"
  from_port                    = 8000
  to_port                      = 8000
}

resource "aws_vpc_security_group_egress_rule" "alb_to_backend" {
  security_group_id            = var.alb_security_group_id
  description                  = "HTTP to backend ECS tasks"
  referenced_security_group_id = aws_security_group.backend.id
  ip_protocol                  = "tcp"
  from_port                    = 8000
  to_port                      = 8000
}

# ECR、Secrets Manager、CloudWatch Logs などの AWS の API に、NAT インスタンスを通して HTTPS でつなぐ。
# VPC エンドポイントを置いていないので、送信先のアドレスを限れない
#trivy:ignore:AWS-0104
resource "aws_vpc_security_group_egress_rule" "backend_https" {
  security_group_id = aws_security_group.backend.id
  description       = "HTTPS to AWS APIs through the NAT instance"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

resource "aws_vpc_security_group_egress_rule" "backend_to_rds" {
  security_group_id            = aws_security_group.backend.id
  description                  = "PostgreSQL to RDS"
  referenced_security_group_id = var.rds_security_group_id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}

resource "aws_vpc_security_group_ingress_rule" "rds_from_backend" {
  security_group_id            = var.rds_security_group_id
  description                  = "PostgreSQL from backend ECS tasks"
  referenced_security_group_id = aws_security_group.backend.id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}

/************************************************************
ログ
************************************************************/
resource "aws_cloudwatch_log_group" "backend" {
  name              = "/ecs/rc-backend-${var.env}"
  retention_in_days = var.log_retention_days
}

resource "aws_cloudwatch_log_group" "db_migrator" {
  name              = "/ecs/rc-db-migrator-${var.env}"
  retention_in_days = var.log_retention_days
}

/************************************************************
Django の SECRET_KEY
************************************************************/
# 値は apply のときに作り、write-only の引数で渡すので、Terraform の state にもコードにも残らない。
# 作り直すときは secret_string_wo_version を1つ上げる
ephemeral "random_password" "django_secret_key" {
  length  = 64
  special = false
}

resource "aws_secretsmanager_secret" "django_secret_key" {
  name        = "realtime-chat/${var.env}/backend/django-secret-key"
  description = "Django SECRET_KEY for the backend"
}

resource "aws_secretsmanager_secret_version" "django_secret_key" {
  secret_id                = aws_secretsmanager_secret.django_secret_key.id
  secret_string_wo         = ephemeral.random_password.django_secret_key.result
  secret_string_wo_version = 1
}

/************************************************************
タスクの実行ロール（ECS がイメージの取得、ログの書き込み、シークレットの読み取りに使う）
************************************************************/
resource "aws_iam_role" "task_execution" {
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

resource "aws_iam_role_policy_attachment" "task_execution" {
  role       = aws_iam_role.task_execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role_policy" "task_execution_secrets" {
  name = "read-backend-secrets"
  role = aws_iam_role.task_execution.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = "secretsmanager:GetSecretValue"
        Resource = [
          var.rds_master_user_secret_arn,
          aws_secretsmanager_secret.django_secret_key.arn,
        ]
      }
    ]
  })
}

/************************************************************
バックエンドのタスクロール（アプリが AWS を呼ぶときの権限）
************************************************************/
resource "aws_iam_role" "backend_task" {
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
resource "aws_iam_role_policy" "backend_task_exec" {
  name = "ecs-exec"
  role = aws_iam_role.backend_task.id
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

/************************************************************
ecspresso が読む値
************************************************************/
resource "aws_ssm_parameter" "ecspresso" {
  for_each = {
    "ecr-repository-url-backend"   = var.ecr_repository_url_backend
    "private-subnet-id-1a"         = var.private_subnet_ids["1a"]
    "private-subnet-id-1c"         = var.private_subnet_ids["1c"]
    "sg-id-backend"                = aws_security_group.backend.id
    "tg-arn-backend"               = var.target_group_arn_backend
    "task-execution-role-arn"      = aws_iam_role.task_execution.arn
    "task-role-arn-backend"        = aws_iam_role.backend_task.arn
    "db-host"                      = var.db_host
    "db-port"                      = tostring(var.db_port)
    "db-name"                      = var.db_name
    "db-master-user-secret-arn"    = var.rds_master_user_secret_arn
    "django-secret-key-secret-arn" = aws_secretsmanager_secret.django_secret_key.arn
  }

  name  = "${local.ssm_prefix}/${each.key}"
  type  = "String"
  value = each.value
}
