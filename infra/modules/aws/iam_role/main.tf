# HCP Terraform の OIDC トークンの sub は、
# organization:<組織>:project:<プロジェクト>:workspace:<ワークスペース>:run_phase:<plan|apply> の形になる。
# PR の speculative plan も run_phase は plan になる。HCP Terraform はフォークからの PR では plan を動かさない
locals {
  hcp_sub_prefix = "organization:${var.hcp_organization}:project:${var.hcp_project}:workspace:${var.hcp_workspace}"

  # var.ecs、var.github_deploy、var.github_image_source、var.scheduler、var.malware_protection が null のときは、それぞれのロールを作らない
  ecs_enabled                 = var.ecs != null
  scheduler_enabled           = var.scheduler != null
  github_deploy_enabled       = var.github_deploy != null
  github_image_source_enabled = var.github_image_source != null
  github_oidc_enabled         = local.github_deploy_enabled || local.github_image_source_enabled
  malware_protection_enabled  = var.malware_protection != null
  github_deploy_arn_prefix    = "arn:aws:%s:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}"

  malware_protection_rule_arn              = "arn:aws:events:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:rule/DO-NOT-DELETE-AmazonGuardDutyMalwareProtectionS3*"
  malware_protection_validation_object_arn = local.malware_protection_enabled ? "${var.malware_protection.bucket_arn}/malware-protection-resource-validation-object" : null
  # 検査とタグ付けは、検査する接頭辞の下のオブジェクトと、計画を作るときに GuardDuty が書き込む検証用のオブジェクトだけに許す
  malware_protection_object_arns = local.malware_protection_enabled ? concat(
    [for prefix in var.malware_protection.object_prefixes : "${var.malware_protection.bucket_arn}/${prefix}*"],
    [local.malware_protection_validation_object_arn],
  ) : []

  # GitHub の OIDC のトークンの sub は repo:<オーナー>@<オーナーの ID>/<リポジトリ>@<リポジトリの ID>:<文脈> の形。
  # 文脈は、ジョブに environment を付けると environment:<名前>、付けないと ref:refs/heads/<ブランチ> になる
  github_deploy_sub = local.github_deploy_enabled ? format(
    "repo:%s@%d/%s@%d:%s",
    split("/", var.github_deploy.repository)[0], var.github_deploy.owner_id,
    split("/", var.github_deploy.repository)[1], var.github_deploy.repository_id,
    var.github_deploy.environment != null ? "environment:${var.github_deploy.environment}" : "ref:refs/heads/${var.github_deploy.branch}",
  ) : null
  github_image_source_sub = local.github_image_source_enabled ? format(
    "repo:%s@%d/%s@%d:environment:%s",
    split("/", var.github_image_source.repository)[0], var.github_image_source.owner_id,
    split("/", var.github_image_source.repository)[1], var.github_image_source.repository_id,
    var.github_image_source.environment,
  ) : null
}

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

/************************************************************
HCP Terraform OIDC Provider
************************************************************/
resource "aws_iam_openid_connect_provider" "hcp_terraform" {
  url            = "https://app.terraform.io"
  client_id_list = ["aws.workload.identity"]
}

/************************************************************
hcp-terraform-plan
************************************************************/
resource "aws_iam_role" "hcp_terraform_plan" {
  name        = "hcp-terraform-plan-${var.env}"
  description = "IAM role for terraform plan from HCP Terraform"
  tags = {
    Name = "hcp-terraform-plan-${var.env}"
  }
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action = "sts:AssumeRoleWithWebIdentity"
        Effect = "Allow"
        Principal = {
          Federated = aws_iam_openid_connect_provider.hcp_terraform.arn
        }
        Condition = {
          StringEquals = {
            "app.terraform.io:aud" = "aws.workload.identity"
            "app.terraform.io:sub" = "${local.hcp_sub_prefix}:run_phase:plan"
          }
        }
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "hcp_terraform_plan" {
  for_each = {
    read_only_access = "arn:aws:iam::aws:policy/ReadOnlyAccess"
  }

  role       = aws_iam_role.hcp_terraform_plan.name
  policy_arn = each.value
}

# 同じ値は、値を作るリソースの属性として state にも入っている。plan は state を読めるので、
# この権限で plan が読める値は増えない
resource "aws_iam_role_policy" "hcp_terraform_plan_secrets" {
  count = length(var.hcp_plan_readable_secret_arns) > 0 ? 1 : 0

  name = "read-terraform-managed-secrets"
  role = aws_iam_role.hcp_terraform_plan.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ReadTerraformManagedSecrets"
        Effect   = "Allow"
        Action   = "secretsmanager:GetSecretValue"
        Resource = var.hcp_plan_readable_secret_arns
      }
    ]
  })
}

/************************************************************
hcp-terraform-apply
************************************************************/
# apply の run は、ワークスペースで人が Confirm & Apply を押したあとにだけ動く
resource "aws_iam_role" "hcp_terraform_apply" {
  name        = "hcp-terraform-apply-${var.env}"
  description = "IAM role for terraform apply from HCP Terraform"
  tags = {
    Name = "hcp-terraform-apply-${var.env}"
  }
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action = "sts:AssumeRoleWithWebIdentity"
        Effect = "Allow"
        Principal = {
          Federated = aws_iam_openid_connect_provider.hcp_terraform.arn
        }
        Condition = {
          StringEquals = {
            "app.terraform.io:aud" = "aws.workload.identity"
            "app.terraform.io:sub" = "${local.hcp_sub_prefix}:run_phase:apply"
          }
        }
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "hcp_terraform_apply" {
  for_each = {
    administrator_access = "arn:aws:iam::aws:policy/AdministratorAccess"
  }

  role       = aws_iam_role.hcp_terraform_apply.name
  policy_arn = each.value
}

/************************************************************
EC2 NATインスタンスへSession ManagerでアクセスするためのIAMロール
************************************************************/
resource "aws_iam_role" "rc_nat" {
  name        = "rc-nat-${var.env}"
  description = "Allows the NAT instance to connect to AWS Systems Manager Session Manager without using SSH."
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action = "sts:AssumeRole"
        Effect = "Allow"
        Principal = {
          Service = "ec2.amazonaws.com"
        }
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "rc_nat" {
  for_each = {
    ssm_managed_instance_core = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
  }

  role       = aws_iam_role.rc_nat.name
  policy_arn = each.value
}

resource "aws_iam_instance_profile" "rc_nat" {
  name = "rc-nat-${var.env}"
  role = aws_iam_role.rc_nat.name
}

/************************************************************
RDSの拡張モニタリングで、OSの指標をCloudWatch Logsに送るためのIAMロール
************************************************************/
resource "aws_iam_role" "rds_monitoring" {
  name        = "rc-rds-monitoring-${var.env}"
  description = "Allows RDS to send Enhanced Monitoring metrics to CloudWatch Logs."
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action = "sts:AssumeRole"
        Effect = "Allow"
        Principal = {
          Service = "monitoring.rds.amazonaws.com"
        }
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "rds_monitoring" {
  for_each = {
    rds_enhanced_monitoring_role = "arn:aws:iam::aws:policy/service-role/AmazonRDSEnhancedMonitoringRole"
  }

  role       = aws_iam_role.rds_monitoring.name
  policy_arn = each.value
}

/************************************************************
AWS Backupが、バックアップを取り、復旧ポイントから復元するためのIAMロール
************************************************************/
resource "aws_iam_role" "backup" {
  count       = var.backup_enabled ? 1 : 0
  name        = "rc-backup-${var.env}"
  description = "Allows AWS Backup to create and restore backups."
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action    = "sts:AssumeRole"
        Effect    = "Allow"
        Principal = { Service = "backup.amazonaws.com" }
        Condition = {
          StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.current.account_id }
        }
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "backup" {
  for_each = var.backup_enabled ? {
    backup   = "arn:aws:iam::aws:policy/service-role/AWSBackupServiceRolePolicyForBackup"
    restores = "arn:aws:iam::aws:policy/service-role/AWSBackupServiceRolePolicyForRestores"
  } : {}

  role       = aws_iam_role.backup[0].name
  policy_arn = each.value
}

/************************************************************
EventBridge Schedulerが、決めた時刻にECSのタスク数を変え、RDSとEC2を止めて動かすためのIAMロール
************************************************************/
resource "aws_iam_role" "scheduler" {
  count       = local.scheduler_enabled ? 1 : 0
  name        = "rc-scheduler-${var.env}"
  description = "Allows EventBridge Scheduler to scale the ECS services and stop and start the RDS and EC2 instances."
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action    = "sts:AssumeRole"
        Effect    = "Allow"
        Principal = { Service = "scheduler.amazonaws.com" }
        Condition = {
          StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.current.account_id }
        }
      }
    ]
  })
}

resource "aws_iam_role_policy" "scheduler" {
  count = local.scheduler_enabled ? 1 : 0
  name  = "stop-and-start-resources"
  role  = aws_iam_role.scheduler[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ScaleEcsServices"
        Effect   = "Allow"
        Action   = "ecs:UpdateService"
        Resource = var.scheduler.ecs_service_arns
      },
      {
        Sid      = "StopAndStartRdsInstances"
        Effect   = "Allow"
        Action   = ["rds:StopDBInstance", "rds:StartDBInstance"]
        Resource = var.scheduler.rds_instance_arns
      },
      {
        Sid      = "StopAndStartEc2Instances"
        Effect   = "Allow"
        Action   = ["ec2:StopInstances", "ec2:StartInstances"]
        Resource = var.scheduler.ec2_instance_arns
      },
    ]
  })
}

/************************************************************
APIのECSタスクの実行ロール（ECSがイメージの取得、ログの書き込み、シークレットの読み取りに使う）
************************************************************/
# マイグレーションのタスクは、RDS のマスターのシークレットを読める別の実行ロールを使う。
# このロールにはマスターのシークレットを読ませない
resource "aws_iam_role" "ecs_task_execution" {
  count       = local.ecs_enabled ? 1 : 0
  name        = "rc-ecs-task-execution-${var.env}"
  description = "Execution role for the API. Allows ECS to pull images, write logs and read the API task secrets."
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
        Resource = [for arn in var.ecs.api_log_group_arns : "${trimsuffix(arn, ":*")}:*"]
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
        Resource = var.ecs.api_task_secret_arns
      }
    ]
  })
}

/************************************************************
マイグレーションのECSタスクの実行ロール
************************************************************/
resource "aws_iam_role" "ecs_task_execution_db_migrator" {
  count       = local.ecs_enabled ? 1 : 0
  name        = "rc-db-migrator-task-execution-${var.env}"
  description = "Execution role for the DB migrator. Allows ECS to pull images, write logs and read the migrator task secrets."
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
resource "aws_iam_role_policy" "ecs_task_execution_db_migrator_pull_and_log" {
  count = local.ecs_enabled ? 1 : 0
  name  = "pull-images-and-write-logs"
  role  = aws_iam_role.ecs_task_execution_db_migrator[0].id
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
        Resource = [for arn in var.ecs.db_migrator_log_group_arns : "${trimsuffix(arn, ":*")}:*"]
      },
    ]
  })
}

resource "aws_iam_role_policy" "ecs_task_execution_db_migrator_secrets" {
  count = local.ecs_enabled ? 1 : 0
  name  = "read-task-secrets"
  role  = aws_iam_role.ecs_task_execution_db_migrator[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = "secretsmanager:GetSecretValue"
        Resource = var.ecs.db_migrator_task_secret_arns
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

# API が RDS の IAM 認証で DB に接続する。ARN の dbuser の後ろは <RDS のインスタンスの ID>/<DB の利用者>
resource "aws_iam_role_policy" "ecs_task_api_db_connect" {
  # count は plan のときに決まる値で決める。api_db_users の要素の値（RDS の resource_id）は、RDS を作る前は決まらないので、リストの長さだけを使う
  count = length(local.ecs_enabled ? var.ecs.api_db_users : []) > 0 ? 1 : 0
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

/************************************************************
GitHub Actions のデプロイ用のロール
************************************************************/
# アプリのデプロイ（イメージの push、ecspresso での ECS の更新、画面のファイルの S3 への配置と CloudFront のキャッシュの削除）にだけ使う。
# Terraform の apply は HCP Terraform のロールで行い、このロールには Terraform の権限を付けない。
# タスク定義に渡す ECS のロール（上の ECS のタスクの実行ロールと API のタスクロール）が要るので、github_deploy を渡すときは ecs も渡す

resource "aws_iam_openid_connect_provider" "github_actions" {
  count          = local.github_oidc_enabled ? 1 : 0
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
            "token.actions.githubusercontent.com:sub" = local.github_deploy_sub
          }
        }
      }
    ]
  })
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
    Statement = concat([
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
      # DB が止まっている時間帯には、サービスを更新せずにデプロイを失敗で終える
      {
        Sid      = "RdsStatus"
        Effect   = "Allow"
        Action   = "rds:DescribeDBInstances"
        Resource = var.github_deploy.rds_instance_arn
      },
      {
        Sid      = "ImageTagParameter"
        Effect   = "Allow"
        Action   = ["ssm:GetParameter", "ssm:GetParameters", "ssm:PutParameter"]
        Resource = "${format(local.github_deploy_arn_prefix, "ssm")}:parameter${var.github_deploy.image_tag_parameter_name}"
      },
      # deploy-prd は、stg のこの値のタグのイメージを prd に写す
      {
        Sid      = "VerifiedImageTagParameter"
        Effect   = "Allow"
        Action   = ["ssm:GetParameter", "ssm:PutParameter"]
        Resource = "${format(local.github_deploy_arn_prefix, "ssm")}:parameter${var.github_deploy.verified_image_tag_parameter_name}"
      },
      # 次のデプロイは、サービスのタスク定義がこの値と違えば、DB への接続の確認を含めてすべての手順を動かす。
      # サービスの更新か DB への接続の確認に失敗したときは、サービスをこの値のタスク定義に戻す
      {
        Sid      = "VerifiedTaskDefinitionParameter"
        Effect   = "Allow"
        Action   = ["ssm:GetParameter", "ssm:PutParameter"]
        Resource = "${format(local.github_deploy_arn_prefix, "ssm")}:parameter${var.github_deploy.verified_task_definition_parameter_name}"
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
      # ecspresso deploy は、サービスの更新が終わるまで、サービスのデプロイ（service-deployment）の状態を読んで待つ。
      # ecs:DescribeServiceDeployments は、service と service-deployment の両方のリソースへの許可が要る
      {
        Sid    = "ServiceDeployments"
        Effect = "Allow"
        Action = "ecs:DescribeServiceDeployments"
        Resource = flatten([
          for name in var.github_deploy.ecs_service_names : [
            "${format(local.github_deploy_arn_prefix, "ecs")}:service/${var.github_deploy.ecs_cluster_name}/${name}",
            "${format(local.github_deploy_arn_prefix, "ecs")}:service-deployment/${var.github_deploy.ecs_cluster_name}/${name}/*",
          ]
        ])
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
        Sid    = "PassTaskRoles"
        Effect = "Allow"
        Action = "iam:PassRole"
        Resource = [
          aws_iam_role.ecs_task_execution[0].arn,
          aws_iam_role.ecs_task_execution_db_migrator[0].arn,
          aws_iam_role.ecs_task_api[0].arn,
        ]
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
      {
        Sid      = "FrontendParameters"
        Effect   = "Allow"
        Action   = ["ssm:GetParameter", "ssm:GetParameters"]
        Resource = "${format(local.github_deploy_arn_prefix, "ssm")}:parameter${var.github_deploy.frontend_parameter_prefix}/*"
      },
      # 配置し終えた commit。次のデプロイは、この commit からの差分で画面を配置し直すかを決める
      {
        Sid      = "FrontendDeployedCommitParameter"
        Effect   = "Allow"
        Action   = "ssm:PutParameter"
        Resource = "${format(local.github_deploy_arn_prefix, "ssm")}:parameter${var.github_deploy.frontend_parameter_prefix}/deployed-commit"
      },
      # aws s3 sync は、一覧で差分を見て、変わったファイルを置き、なくなったファイルを消す
      {
        Sid      = "FrontendBucketList"
        Effect   = "Allow"
        Action   = "s3:ListBucket"
        Resource = var.github_deploy.frontend_bucket_arn
      },
      {
        Sid      = "FrontendObjects"
        Effect   = "Allow"
        Action   = ["s3:PutObject", "s3:DeleteObject"]
        Resource = "${var.github_deploy.frontend_bucket_arn}/*"
      },
      {
        Sid      = "CloudFrontInvalidation"
        Effect   = "Allow"
        Action   = ["cloudfront:CreateInvalidation", "cloudfront:GetInvalidation"]
        Resource = var.github_deploy.cloudfront_distribution_arn
      },
      ], length(var.github_deploy.step_functions_ecr_repository_arns) == 0 ? [] : [
      {
        Sid    = "EcrPushStepFunctions"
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
        Resource = var.github_deploy.step_functions_ecr_repository_arns
      },
    ])
  })
}

/************************************************************
GitHub Actions がイメージを読むロール
************************************************************/
# 別のアカウントの環境にデプロイするジョブが、この環境で DB への接続を確かめたイメージのタグを読み、
# そのイメージを取得する。書き込みの権限は付けない

resource "aws_iam_role" "github_image_source" {
  count       = local.github_image_source_enabled ? 1 : 0
  name        = "github-image-source-${var.env}"
  description = "Reads the verified backend image from GitHub Actions"
  tags = {
    Name = "github-image-source-${var.env}"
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
            "token.actions.githubusercontent.com:sub" = local.github_image_source_sub
          }
        }
      }
    ]
  })
}

# ecr:GetAuthorizationToken は、AWS の仕様でリソースを指定できないので、Resource を * にする
#trivy:ignore:AWS-0057
resource "aws_iam_role_policy" "github_image_source" {
  count = local.github_image_source_enabled ? 1 : 0
  name  = "image-source"
  role  = aws_iam_role.github_image_source[0].id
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
        Sid    = "EcrPull"
        Effect = "Allow"
        Action = [
          "ecr:BatchGetImage",
          "ecr:DescribeImages",
          "ecr:DescribeRepositories",
          "ecr:GetDownloadUrlForLayer",
        ]
        Resource = var.github_image_source.ecr_repository_arn
      },
      {
        Sid      = "VerifiedImageTagParameter"
        Effect   = "Allow"
        Action   = "ssm:GetParameter"
        Resource = "${format(local.github_deploy_arn_prefix, "ssm")}:parameter${var.github_image_source.verified_image_tag_parameter_name}"
      },
    ]
  })
}

/************************************************************
GuardDuty の S3 のマルウェア検査が、オブジェクトを読んで検査の結果のタグを付けるためのIAMロール
************************************************************/
# 信頼ポリシーと権限は、AWS の資料（GuardDuty ユーザーガイドの「Create or update IAM role policy」）のひな形に合わせる。
# バケットは SSE-S3 で暗号化するので、KMS の権限は要らない
resource "aws_iam_role" "malware_protection" {
  count       = local.malware_protection_enabled ? 1 : 0
  name        = "rc-malware-protection-${var.env}"
  description = "Allows GuardDuty Malware Protection for S3 to scan and tag objects."
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action    = "sts:AssumeRole"
        Effect    = "Allow"
        Principal = { Service = "malware-protection-plan.guardduty.amazonaws.com" }
      }
    ]
  })
}

# GuardDuty は、名前が DO-NOT-DELETE-AmazonGuardDutyMalwareProtectionS3 から始まる EventBridge の管理ルールを作り、
# バケットの EventBridge への通知を有効にして、オブジェクトの作成を受け取る。
# 計画を作るときに、バケットの直下に検証用のオブジェクトを書き込んで、権限を確かめる。
# 管理ルールの名前の後半は GuardDuty が決め、検査するオブジェクトのキーは毎回変わるので、Resource にワイルドカードを使う
#trivy:ignore:AWS-0057
resource "aws_iam_role_policy" "malware_protection" {
  count = local.malware_protection_enabled ? 1 : 0
  name  = "scan-and-tag-objects"
  role  = aws_iam_role.malware_protection[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "AllowManagedRuleToSendS3EventsToGuardDuty"
        Effect   = "Allow"
        Action   = ["events:PutRule", "events:DeleteRule", "events:PutTargets", "events:RemoveTargets"]
        Resource = local.malware_protection_rule_arn
        Condition = {
          StringLike = { "events:ManagedBy" = "malware-protection-plan.guardduty.amazonaws.com" }
        }
      },
      {
        Sid      = "AllowGuardDutyToMonitorEventBridgeManagedRule"
        Effect   = "Allow"
        Action   = ["events:DescribeRule", "events:ListTargetsByRule"]
        Resource = local.malware_protection_rule_arn
      },
      {
        Sid    = "AllowPostScanTag"
        Effect = "Allow"
        Action = [
          "s3:PutObjectTagging",
          "s3:GetObjectTagging",
          "s3:PutObjectVersionTagging",
          "s3:GetObjectVersionTagging",
        ]
        Resource = local.malware_protection_object_arns
      },
      {
        Sid      = "AllowEnableS3EventBridgeEvents"
        Effect   = "Allow"
        Action   = ["s3:PutBucketNotification", "s3:GetBucketNotification"]
        Resource = var.malware_protection.bucket_arn
      },
      {
        Sid      = "AllowPutValidationObject"
        Effect   = "Allow"
        Action   = "s3:PutObject"
        Resource = local.malware_protection_validation_object_arn
      },
      {
        Sid      = "AllowCheckBucketOwnership"
        Effect   = "Allow"
        Action   = "s3:ListBucket"
        Resource = var.malware_protection.bucket_arn
      },
      {
        Sid      = "AllowMalwareScan"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:GetObjectVersion"]
        Resource = local.malware_protection_object_arns
      },
    ]
  })
}
