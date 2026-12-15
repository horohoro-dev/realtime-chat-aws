locals {
  # var.ecs、var.github_deploy、var.github_image_source、var.scheduler、var.malware_protection、var.attachments_lambda、var.compress_video、var.avatar_image が null のときは、それぞれのロールを作らない
  ecs_enabled                 = var.ecs != null
  scheduler_enabled           = var.scheduler != null
  github_deploy_enabled       = var.github_deploy != null
  github_image_source_enabled = var.github_image_source != null
  github_oidc_enabled         = local.github_deploy_enabled || local.github_image_source_enabled
  malware_protection_enabled  = var.malware_protection != null
  attachments_lambda_enabled  = var.attachments_lambda != null
  attachments_sfn_enabled     = var.attachments_state_machine != null
  compress_video_enabled      = var.compress_video != null
  avatar_image_enabled        = var.avatar_image != null
  # count に使う。api_attachments の ARN は、バケットを同じ apply で作るときは plan では決まらないが、
  # この式は api_attachments が null かどうかだけを見るので、plan で値が決まる
  api_attachments_enabled = local.ecs_enabled ? var.ecs.api_attachments != null : false
  api_avatars_enabled     = local.ecs_enabled ? var.ecs.api_avatars != null : false

  malware_protection_rule_arn              = "arn:aws:events:${data.aws_region.current.region}:${data.aws_caller_identity.current.account_id}:rule/DO-NOT-DELETE-AmazonGuardDutyMalwareProtectionS3*"
  malware_protection_validation_object_arn = local.malware_protection_enabled ? "${var.malware_protection.bucket_arn}/malware-protection-resource-validation-object" : null
  # 検査とタグ付けは、検査する接頭辞の下のオブジェクトと、計画を作るときに GuardDuty が書き込む検証用のオブジェクトだけに許す
  malware_protection_object_arns = local.malware_protection_enabled ? concat(
    [for prefix in var.malware_protection.object_prefixes : "${var.malware_protection.bucket_arn}/${prefix}*"],
    [local.malware_protection_validation_object_arn],
  ) : []
}

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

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

# API は、ブラウザに渡す署名付き POST と GET の URL を、このロールの権限で署名する。
# アップロードされた元のファイルの有無と大きさは、attachments/ の接頭辞の ListObjectsV2 で確かめる
resource "aws_iam_role_policy" "ecs_task_api_attachments" {
  count = local.api_attachments_enabled ? 1 : 0
  name  = "attachments"
  role  = aws_iam_role.ecs_task_api[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "UploadOriginals"
        Effect   = "Allow"
        Action   = "s3:PutObject"
        Resource = "${var.ecs.api_attachments.bucket_arn}/attachments/*"
      },
      {
        Sid    = "DownloadAttachments"
        Effect = "Allow"
        Action = "s3:GetObject"
        Resource = [
          "${var.ecs.api_attachments.bucket_arn}/attachments/*",
          "${var.ecs.api_attachments.bucket_arn}/thumbnails/*",
          "${var.ecs.api_attachments.bucket_arn}/display/*",
        ]
      },
      {
        Sid      = "ListOriginals"
        Effect   = "Allow"
        Action   = "s3:ListBucket"
        Resource = var.ecs.api_attachments.bucket_arn
        Condition = {
          StringLike = { "s3:prefix" = "attachments/*" }
        }
      },
      {
        Sid      = "StartProcessing"
        Effect   = "Allow"
        Action   = "states:StartExecution"
        Resource = var.ecs.api_attachments.state_machine_arn
      },
    ]
  })
}

# API は、プロフィール画像の元のファイルを上げる署名付き POST と、画像を配る署名付き GET の URL を、
# このロールの権限で署名する。元のファイルは検査の前は HeadObject を拒まれるので、
# アップロードの有無と大きさは avatar-uploads/ の接頭辞の ListObjectsV2 で確かめる
resource "aws_iam_role_policy" "ecs_task_api_avatars" {
  count = local.api_avatars_enabled ? 1 : 0
  name  = "avatars"
  role  = aws_iam_role.ecs_task_api[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "UploadOriginals"
        Effect   = "Allow"
        Action   = "s3:PutObject"
        Resource = "${var.ecs.api_avatars.bucket_arn}/avatar-uploads/*"
      },
      {
        Sid      = "ListOriginals"
        Effect   = "Allow"
        Action   = "s3:ListBucket"
        Resource = var.ecs.api_avatars.bucket_arn
        Condition = {
          StringLike = { "s3:prefix" = "avatar-uploads/*" }
        }
      },
      {
        Sid      = "DownloadAndDeleteAvatars"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:DeleteObject"]
        Resource = "${var.ecs.api_avatars.bucket_arn}/avatars/*"
      },
      {
        Sid      = "CreateAvatars"
        Effect   = "Allow"
        Action   = "lambda:InvokeFunction"
        Resource = var.ecs.api_avatars.function_arn
      },
    ]
  })
}

/************************************************************
添付ファイルの処理のステートマシンの実行ロール
************************************************************/
resource "aws_iam_role" "attachments_state_machine" {
  count       = local.attachments_sfn_enabled ? 1 : 0
  name        = "rc-attachments-state-machine-${var.env}"
  description = "Execution role for the Step Functions state machine that processes attachments."
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action    = "sts:AssumeRole"
        Effect    = "Allow"
        Principal = { Service = "states.amazonaws.com" }
        Condition = {
          StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.current.account_id }
        }
      }
    ]
  })
}

resource "aws_iam_role_policy" "attachments_state_machine" {
  count = local.attachments_sfn_enabled ? 1 : 0
  name  = "process-attachments"
  role  = aws_iam_role.attachments_state_machine[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        # 定義は関数を :$LATEST を付けた ARN で呼ぶ
        Sid    = "InvokeFunctions"
        Effect = "Allow"
        Action = "lambda:InvokeFunction"
        Resource = flatten([
          for arn in var.attachments_state_machine.lambda_function_arns : [arn, "${arn}:$LATEST"]
        ])
      },
      {
        # GetObject は、元の PDF を display/ に写すときに要る
        Sid      = "ReadAndDeleteOriginals"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:DeleteObject"]
        Resource = "${var.attachments_state_machine.bucket_arn}/attachments/*"
      },
      {
        Sid      = "WritePdfCopies"
        Effect   = "Allow"
        Action   = "s3:PutObject"
        Resource = "${var.attachments_state_machine.bucket_arn}/display/*"
      },
    ]
  })
}

/************************************************************
Step Functions から呼ぶ、添付ファイルのサムネイルと表示用のファイルを作る Lambda の実行ロール
************************************************************/
resource "aws_iam_role" "attachments_processing" {
  count       = local.attachments_lambda_enabled ? 1 : 0
  name        = "rc-attachments-processing-${var.env}"
  description = "Execution role for the Lambda functions that create thumbnails and display files of attachments."
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action    = "sts:AssumeRole"
        Effect    = "Allow"
        Principal = { Service = "lambda.amazonaws.com" }
        Condition = {
          StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.current.account_id }
        }
      }
    ]
  })
}

resource "aws_iam_role_policy" "attachments_processing" {
  count = local.attachments_lambda_enabled ? 1 : 0
  name  = "process-attachments"
  role  = aws_iam_role.attachments_processing[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ReadOriginals"
        Effect   = "Allow"
        Action   = "s3:GetObject"
        Resource = "${var.attachments_lambda.bucket_arn}/attachments/*"
      },
      {
        Sid    = "WriteThumbnailsAndDisplayFiles"
        Effect = "Allow"
        Action = "s3:PutObject"
        Resource = [
          "${var.attachments_lambda.bucket_arn}/thumbnails/*",
          "${var.attachments_lambda.bucket_arn}/display/*",
        ]
      },
      {
        Sid      = "WriteLogs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = [for arn in var.attachments_lambda.processing_log_group_arns : "${trimsuffix(arn, ":*")}:*"]
      },
    ]
  })
}

/************************************************************
Step Functions から呼ぶ、添付ファイルの処理の結果を API に知らせる Lambda の実行ロール
************************************************************/
resource "aws_iam_role" "attachments_notify_result" {
  count       = local.attachments_lambda_enabled ? 1 : 0
  name        = "rc-notify-result-${var.env}"
  description = "Execution role for the Lambda function that notifies attachment results to the API."
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action    = "sts:AssumeRole"
        Effect    = "Allow"
        Principal = { Service = "lambda.amazonaws.com" }
        Condition = {
          StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.current.account_id }
        }
      }
    ]
  })
}

# VPC の中の Lambda は、ネットワークインターフェースの作成と削除に、リソースを指定できない EC2 の操作を使う。
# このマネージドポリシーは、その操作と、CloudWatch Logs へのログの書き込みを許す
resource "aws_iam_role_policy_attachment" "attachments_notify_result" {
  for_each = local.attachments_lambda_enabled ? {
    vpc_access_execution = "arn:aws:iam::aws:policy/service-role/AWSLambdaVPCAccessExecutionRole"
  } : {}

  role       = aws_iam_role.attachments_notify_result[0].name
  policy_arn = each.value
}

resource "aws_iam_role_policy" "attachments_notify_result" {
  count = local.attachments_lambda_enabled ? 1 : 0
  name  = "read-internal-token"
  role  = aws_iam_role.attachments_notify_result[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = "secretsmanager:GetSecretValue"
        Resource = var.attachments_lambda.internal_token_secret_arn
      }
    ]
  })
}

/************************************************************
GuardDuty の検査の結果を API に知らせる Lambda の実行ロール
************************************************************/
resource "aws_iam_role" "attachments_scan_result" {
  count       = local.attachments_lambda_enabled ? 1 : 0
  name        = "rc-scan-result-${var.env}"
  description = "Execution role for the Lambda function that sends GuardDuty malware scan results of attachments to the API."
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action    = "sts:AssumeRole"
        Effect    = "Allow"
        Principal = { Service = "lambda.amazonaws.com" }
        Condition = {
          StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.current.account_id }
        }
      }
    ]
  })
}

# VPC の中の Lambda は、ネットワークインターフェースの作成と削除に、リソースを指定できない EC2 の操作を使う。
# このマネージドポリシーは、その操作と、CloudWatch Logs へのログの書き込みを許す
resource "aws_iam_role_policy_attachment" "attachments_scan_result" {
  for_each = local.attachments_lambda_enabled ? {
    vpc_access_execution = "arn:aws:iam::aws:policy/service-role/AWSLambdaVPCAccessExecutionRole"
  } : {}

  role       = aws_iam_role.attachments_scan_result[0].name
  policy_arn = each.value
}

resource "aws_iam_role_policy" "attachments_scan_result" {
  count = local.attachments_lambda_enabled ? 1 : 0
  name  = "read-internal-token"
  role  = aws_iam_role.attachments_scan_result[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = "secretsmanager:GetSecretValue"
        Resource = var.attachments_lambda.internal_token_secret_arn
      }
    ]
  })
}

/************************************************************
Step Functions から呼ぶ、添付の動画を圧縮し、サムネイルを作る Lambda の実行ロール
************************************************************/
resource "aws_iam_role" "compress_video" {
  count       = local.compress_video_enabled ? 1 : 0
  name        = "rc-compress-video-${var.env}"
  description = "Execution role for the Lambda function that compresses attached videos and creates their thumbnails."
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action    = "sts:AssumeRole"
        Effect    = "Allow"
        Principal = { Service = "lambda.amazonaws.com" }
        Condition = {
          StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.current.account_id }
        }
      }
    ]
  })
}

resource "aws_iam_role_policy" "compress_video" {
  count = local.compress_video_enabled ? 1 : 0
  name  = "compress-videos"
  role  = aws_iam_role.compress_video[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ReadOriginals"
        Effect   = "Allow"
        Action   = "s3:GetObject"
        Resource = "${var.compress_video.bucket_arn}/attachments/*"
      },
      {
        Sid    = "WriteThumbnailsAndDisplayFiles"
        Effect = "Allow"
        Action = "s3:PutObject"
        Resource = [
          "${var.compress_video.bucket_arn}/thumbnails/*",
          "${var.compress_video.bucket_arn}/display/*",
        ]
      },
      {
        Sid      = "WriteLogs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${trimsuffix(var.compress_video.log_group_arn, ":*")}:*"
      },
    ]
  })
}

/************************************************************
API が同期で呼ぶ、プロフィール画像を作る Lambda の実行ロール
************************************************************/
resource "aws_iam_role" "avatar_image" {
  count       = local.avatar_image_enabled ? 1 : 0
  name        = "rc-avatar-image-${var.env}"
  description = "Execution role for the Lambda function that creates profile images."
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action    = "sts:AssumeRole"
        Effect    = "Allow"
        Principal = { Service = "lambda.amazonaws.com" }
        Condition = {
          StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.current.account_id }
        }
      }
    ]
  })
}

resource "aws_iam_role_policy" "avatar_image" {
  count = local.avatar_image_enabled ? 1 : 0
  name  = "create-avatars"
  role  = aws_iam_role.avatar_image[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ReadAndDeleteOriginals"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:DeleteObject"]
        Resource = "${var.avatar_image.bucket_arn}/avatar-uploads/*"
      },
      {
        Sid      = "WriteAvatars"
        Effect   = "Allow"
        Action   = "s3:PutObject"
        Resource = "${var.avatar_image.bucket_arn}/avatars/*"
      },
      {
        Sid      = "WriteLogs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${trimsuffix(var.avatar_image.log_group_arn, ":*")}:*"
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

/************************************************************
Amazon Q Developer in chat applications が、SNS のトピックの通知を Slack に送るときに引き受けるロール
************************************************************/
# 通知を送るだけなので、権限のポリシーは付けない
resource "aws_iam_role" "chatbot" {
  count       = var.chatbot_enabled ? 1 : 0
  name        = "rc-chatbot-${var.env}"
  description = "Role assumed by Amazon Q Developer in chat applications to send alerts to Slack."
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action    = "sts:AssumeRole"
        Effect    = "Allow"
        Principal = { Service = "chatbot.amazonaws.com" }
      }
    ]
  })
}
