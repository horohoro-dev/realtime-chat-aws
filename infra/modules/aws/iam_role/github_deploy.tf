/************************************************************
GitHub Actions のデプロイ用のロール
************************************************************/
# アプリのデプロイ（イメージの push、ecspresso での ECS の更新）にだけ使う。
# Terraform の apply は HCP Terraform のロールで行い、このロールには Terraform の権限を付けない。
# タスク定義に渡す ECS のロール（ecs.tf）が要るので、github_deploy を渡すときは ecs も渡す

locals {
  github_deploy_enabled         = var.github_deploy != null
  github_deploy_owner           = local.github_deploy_enabled ? split("/", var.github_deploy.repository)[0] : null
  github_deploy_repository_name = local.github_deploy_enabled ? split("/", var.github_deploy.repository)[1] : null
}

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

resource "aws_iam_openid_connect_provider" "github_actions" {
  count          = local.github_deploy_enabled ? 1 : 0
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

resource "aws_iam_role" "github_deploy" {
  count       = local.github_deploy_enabled ? 1 : 0
  name        = "github-deploy-${var.env}"
  description = "Deploys the application from GitHub Actions"
  tags = {
    Name = "github-deploy-${var.env}"
  }
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action    = "sts:AssumeRoleWithWebIdentity"
        Effect    = "Allow"
        Principal = { Federated = aws_iam_openid_connect_provider.github_actions[0].arn }
        Condition = {
          StringEquals = {
            "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
            # GitHub の OIDC のトークンの sub は repo:<オーナー>@<オーナーの ID>/<リポジトリ>@<リポジトリの ID>:ref:refs/heads/<ブランチ> の形。
            # ワークフローのジョブに environment を付けると sub の形が変わり、引き受けられなくなる
            "token.actions.githubusercontent.com:sub" = "repo:${local.github_deploy_owner}@${var.github_deploy.owner_id}/${local.github_deploy_repository_name}@${var.github_deploy.repository_id}:ref:refs/heads/${var.github_deploy.branch}"
          }
        }
      }
    ]
  })
}

locals {
  github_deploy_arn_prefix = "arn:aws:%s:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}"
}

# 次の操作は、AWS の仕様でリソースを指定できないので、Resource を * にする。
# - ecr:GetAuthorizationToken
# - ecs:RegisterTaskDefinition、ecs:DescribeTaskDefinition
# - application-autoscaling:DescribeScalableTargets（ecspresso がサービスの状態を見るときに呼ぶ）
#trivy:ignore:AWS-0057
resource "aws_iam_role_policy" "github_deploy" {
  count = local.github_deploy_enabled ? 1 : 0
  name  = "deploy"
  role  = aws_iam_role.github_deploy[0].id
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
        Sid    = "EcrPush"
        Effect = "Allow"
        Action = [
          "ecr:BatchCheckLayerAvailability",
          "ecr:BatchGetImage",
          "ecr:CompleteLayerUpload",
          "ecr:DescribeImages",
          "ecr:InitiateLayerUpload",
          "ecr:PutImage",
          "ecr:UploadLayerPart",
        ]
        Resource = var.github_deploy.ecr_repository_arn
      },
      {
        Sid      = "ImageTagParameter"
        Effect   = "Allow"
        Action   = ["ssm:GetParameter", "ssm:GetParameters", "ssm:PutParameter"]
        Resource = "${format(local.github_deploy_arn_prefix, "ssm")}:parameter${var.github_deploy.image_tag_parameter_name}"
      },
      {
        Sid      = "EcspressoParameters"
        Effect   = "Allow"
        Action   = ["ssm:GetParameter", "ssm:GetParameters"]
        Resource = "${format(local.github_deploy_arn_prefix, "ssm")}:parameter${var.github_deploy.ecspresso_parameter_prefix}/*"
      },
      {
        Sid      = "TaskDefinitions"
        Effect   = "Allow"
        Action   = ["ecs:RegisterTaskDefinition", "ecs:DescribeTaskDefinition"]
        Resource = "*"
      },
      {
        Sid      = "TagOnCreate"
        Effect   = "Allow"
        Action   = "ecs:TagResource"
        Resource = "*"
        Condition = {
          StringEquals = {
            "ecs:CreateAction" = ["RegisterTaskDefinition", "CreateService", "RunTask"]
          }
        }
      },
      {
        Sid      = "Cluster"
        Effect   = "Allow"
        Action   = "ecs:DescribeClusters"
        Resource = var.github_deploy.ecs_cluster_arn
      },
      {
        Sid    = "Services"
        Effect = "Allow"
        Action = ["ecs:CreateService", "ecs:DescribeServices", "ecs:UpdateService", "ecs:ListServiceDeployments"]
        Resource = [
          for name in var.github_deploy.ecs_service_names :
          "${format(local.github_deploy_arn_prefix, "ecs")}:service/${var.github_deploy.ecs_cluster_name}/${name}"
        ]
      },
      # ecspresso deploy は、サービスの更新が終わるまで、サービスのデプロイ（service-deployment）の状態を読んで待つ
      {
        Sid    = "ServiceDeployments"
        Effect = "Allow"
        Action = "ecs:DescribeServiceDeployments"
        Resource = [
          for name in var.github_deploy.ecs_service_names :
          "${format(local.github_deploy_arn_prefix, "ecs")}:service-deployment/${var.github_deploy.ecs_cluster_name}/${name}/*"
        ]
      },
      {
        Sid    = "RunTask"
        Effect = "Allow"
        Action = "ecs:RunTask"
        Resource = [
          for family in var.github_deploy.ecs_run_task_families :
          "${format(local.github_deploy_arn_prefix, "ecs")}:task-definition/${family}:*"
        ]
        Condition = {
          ArnEquals = { "ecs:cluster" = var.github_deploy.ecs_cluster_arn }
        }
      },
      {
        Sid      = "Tasks"
        Effect   = "Allow"
        Action   = ["ecs:DescribeTasks", "ecs:StopTask"]
        Resource = "${format(local.github_deploy_arn_prefix, "ecs")}:task/${var.github_deploy.ecs_cluster_name}/*"
      },
      {
        Sid      = "ListTasks"
        Effect   = "Allow"
        Action   = "ecs:ListTasks"
        Resource = "*"
        Condition = {
          ArnEquals = { "ecs:cluster" = var.github_deploy.ecs_cluster_arn }
        }
      },
      {
        Sid      = "AutoScalingRead"
        Effect   = "Allow"
        Action   = "application-autoscaling:DescribeScalableTargets"
        Resource = "*"
      },
      {
        Sid      = "PassTaskRoles"
        Effect   = "Allow"
        Action   = "iam:PassRole"
        Resource = [aws_iam_role.ecs_task_execution[0].arn, aws_iam_role.ecs_task_api[0].arn]
        Condition = {
          StringEquals = { "iam:PassedToService" = "ecs-tasks.amazonaws.com" }
        }
      },
      {
        Sid      = "ReadTaskLogs"
        Effect   = "Allow"
        Action   = ["logs:GetLogEvents", "logs:FilterLogEvents"]
        Resource = [for arn in var.github_deploy.log_group_arns : "${trimsuffix(arn, ":*")}:*"]
      },
    ]
  })
}
