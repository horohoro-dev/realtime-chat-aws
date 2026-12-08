locals {
  env       = "stg"
  region    = "ap-northeast-1"
  base_host = "stg.horohoro-dev-rc.com"
  # 画面と API（CloudFront）、Cognito のカスタムドメイン、ALB（CloudFront のオリジン）のホスト名
  app_host  = local.base_host
  auth_host = "auth.${local.base_host}"
  alb_host  = "alb.${local.base_host}"

  # HCP Terraform の組織、プロジェクト、ワークスペース
  hcp_organization = "horohoro-dev"
  hcp_project      = "realtime-chat"
  hcp_workspace    = "realtime-chat-${local.env}"

  # GitHub Actions のデプロイ（.github/workflows/deploy-stg.yml）は、このブランチへの push で動く
  github_repository = "horohoro-dev/realtime-chat-aws"
  # GitHub の API（GET /repos/<owner>/<name>）の owner.id と id
  github_owner_id      = 246857510
  github_repository_id = 1471770363
  deploy_branch        = "develop"
  # prd にデプロイするジョブ（.github/workflows/deploy-prd.yml）の GitHub の Environment。
  # このジョブだけが、stg で確かめたイメージを読むロールを引き受けられる
  prd_deploy_environment = "prd"

  ecr = {
    # すべてのイメージを新しいほうから数えて残す数。デプロイしたイメージもこの数に入る
    keep_image_count = 5
    # デプロイが成功したイメージ（deployed- のタグ）を残す数
    keep_deployed_image_count = 5
    # 添付の処理の Lambda の関数の、backend/ops/step-functions/ のフォルダの名前。
    # リポジトリは rc-<フォルダの名前>-stg。.github/workflows/deploy-step-functions-stg.yml の matrix と合わせる
    step_functions = ["compress-image", "thumbnail-pdf", "notify-result", "compress-video", "scan-result"]
  }

  ecs = {
    # 名前は backend/ecspresso/ の定義と合わせる
    service_name_api        = "rc-api-${local.env}"
    task_family_api         = "rc-api-${local.env}"
    task_family_db_migrator = "rc-db-migrator-${local.env}"
    container_insights      = "disabled"
    log_retention_in_days   = 30
  }
  # mk/aws.mk の IMAGE_TAG_PARAMETER と同じ名前
  image_tag_parameter_name_backend = "/realtime-chat/${local.env}/backend/image-tag"
  # .github/workflows/deploy-stg.yml の VERIFIED_IMAGE_TAG_PARAMETER、VERIFIED_TASK_DEFINITION_PARAMETER と同じ名前
  verified_image_tag_parameter_name_backend       = "/realtime-chat/${local.env}/backend/verified-image-tag"
  verified_task_definition_parameter_name_backend = "/realtime-chat/${local.env}/backend/verified-task-definition"

  rds = {
    instance_class        = "db.t4g.micro"
    multi_az              = false
    allocated_storage     = 20
    max_allocated_storage = 100
    # 時間帯は UTC。日本時間の毎日 1:00〜1:30 にバックアップ、月曜 2:00〜2:30 にメンテナンス。
    # RDS は止まっている間はバックアップをせず、バックアップ中は止められないので、
    # scheduler.cron.stop（3:00）より前の、動いている時間帯に置く
    backup_retention_period               = 7
    backup_window                         = "16:00-16:30"
    maintenance_window                    = "sun:17:00-sun:17:30"
    performance_insights_retention_period = 7
    monitoring_interval                   = 60
    deletion_protection                   = true
    # API が IAM 認証で接続する DB の利用者。マイグレーションのタスク（grant_app_db_user）が作る
    app_username = "rc_app"
  }

  attachments = {
    # キーの接頭辞ごとの、作ってから消すまでの日数。
    # attachments/ は元のファイルの一時置き場で、処理の後に Step Functions が消す。消し損ねたもの、
    # どのメッセージにも付かなかったもの、署名付き POST の期限の間に上げ直されたものを1日で消す。
    # thumbnails/ と display/ の90日は、API の保存期間（backend/apps/rooms/attachments.py の RETENTION_PERIOD）と同じ
    expiration_days = {
      "attachments/" = 1
      "thumbnails/"  = 90
      "display/"     = 90
    }
    # GuardDuty がマルウェアを検査するキーの接頭辞。元のファイルを置く場所
    scan_prefixes = ["attachments/"]
    # 添付ファイルを処理する Step Functions のステートマシン。ステートマシンは Terraform の外で作るので、ARN を名前から組み立てる
    state_machine_arn = "arn:aws:states:${local.region}:${data.aws_caller_identity.current.account_id}:stateMachine:rc-attachments-${local.env}"
    # 結果を知らせる Lambda が呼ぶ、API の内部向けの入口。ALB の証明書と ALLOWED_HOSTS に合うホスト名で呼ぶ
    results_api_url = "https://${local.alb_host}/api/internal/attachments/results/"
    # GuardDuty の検査の結果を知らせる Lambda が呼ぶ、API の内部向けの入口
    scan_results_api_url = "https://${local.alb_host}/api/internal/attachments/scan-results/"
    # CloudFront で止める、VPC の中からだけ呼ぶ入口
    internal_path_prefixes       = ["/api/internal/"]
    lambda_log_retention_in_days = 30
  }

  # 添付の処理の Lambda の関数の名前。ロググループの名前に使うので、modules/aws/lambda が作る関数の名前（rc-<フォルダの名前>-<env>）と合わせる。
  # compress-image、thumbnail-pdf、compress-video が、サムネイルと表示用のファイルを作る
  step_functions_lambda_function_names = {
    for name in local.ecr.step_functions : name => "rc-${name}-${local.env}"
  }

  # WebSocket の配信に使う ElastiCache Serverless の使用量の上限。
  # 配信はデータを残さないので、データの量は最小の課金の単位（100 MB）に収まる
  elasticache = {
    max_data_storage_gb = 1
    max_ecpu_per_second = 5000
  }

  waf = {
    # 1つの IP から5分に2000件まで。画面は3秒ごとにメッセージを取り直すので、1つの画面で5分に約100件になる
    rate_limit = {
      limit                 = 2000
      evaluation_window_sec = 300
    }
    log_retention_in_days = 30
  }

  # 日本時間の毎日 12:00〜翌 3:00 だけ動かす。変えたときは、.github/workflows/deploy-stg.yml の VITE_SERVICE_HOURS（メンテナンスのページに出す時間帯）も変える
  scheduler = {
    timezone = "Asia/Tokyo"
    cron = {
      stop      = "cron(0 3 * * ? *)"
      start     = "cron(30 11 * * ? *)"
      start_ecs = "cron(0 12 * * ? *)"
    }
    # backend/ecspresso/api/stg/ecs-service-def.json の desiredCount と合わせる
    ecs_desired_count = 1
  }

  public_subnet_ids = {
    "1a" = module.subnet.id_public_1a
    "1c" = module.subnet.id_public_1c
  }
  private_subnet_ids = {
    "1a" = module.subnet.id_private_1a
    "1c" = module.subnet.id_private_1c
  }
  private_subnet_cidr_blocks = [
    module.subnet.cidr_block_private_1a,
    module.subnet.cidr_block_private_1c,
  ]
}

# 通知を送る Slack のワークスペースとチャンネルの ID。HCP Terraform のワークスペースの Terraform の変数で渡す（docs/operations/slack-alerts.md）
variable "slack_team_id" {
  type    = string
  default = null
}

variable "slack_channel_id" {
  type    = string
  default = null
}
