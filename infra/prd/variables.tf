locals {
  env       = "prd"
  region    = "ap-northeast-1"
  base_host = "horohoro-dev-rc.com"
  # 画面と API（CloudFront）、Cognito のカスタムドメイン、ALB（CloudFront のオリジン）のホスト名
  app_host  = local.base_host
  auth_host = "auth.${local.base_host}"
  alb_host  = "alb.${local.base_host}"

  # 1c の NAT インスタンスの AMI。1a から作った AMI で、NAT の設定（IP 転送、iptables）を含む
  nat_1c_ami_id = "ami-0fcea072e58e324c4"

  # GitHub Actions のデプロイ（.github/workflows/deploy-prd.yml）は、この GitHub の Environment を付けたジョブで動く。
  # Environment の保護のルールで、人の承認と、main ブランチだけからのデプロイを決める
  github_repository = "horohoro-dev/realtime-chat-aws"
  # GitHub の API（GET /repos/<owner>/<name>）の owner.id と id
  github_owner_id      = 246857510
  github_repository_id = 1471770363
  deploy_environment   = "prd"
  # .github/workflows/deploy-prd.yml が backend-deploy に渡す image-tag-parameter、
  # VERIFIED_IMAGE_TAG_PARAMETER、VERIFIED_TASK_DEFINITION_PARAMETER と同じ名前
  image_tag_parameter_name_backend                = "/realtime-chat/${local.env}/backend/image-tag"
  verified_image_tag_parameter_name_backend       = "/realtime-chat/${local.env}/backend/verified-image-tag"
  verified_task_definition_parameter_name_backend = "/realtime-chat/${local.env}/backend/verified-task-definition"

  ecr = {
    # すべてのイメージを新しいほうから数えて残す数。デプロイしたイメージもこの数に入る
    keep_image_count = 5
    # デプロイが成功したイメージ（deployed- のタグ）を残す数
    keep_deployed_image_count = 5
    # Step Functions から呼ぶ Lambda の関数の、backend/ops/step-functions/ のフォルダの名前。リポジトリは rc-<フォルダの名前>-prd
    step_functions = ["compress-image", "thumbnail-pdf", "notify-result", "compress-video", "scan-result"]
    # プロフィール画像の Lambda の関数の、backend/ops/avatar/ のフォルダの名前。リポジトリは rc-<フォルダの名前>-prd
    avatar = ["avatar-image"]
  }

  # 添付の処理とプロフィール画像の Lambda の関数の名前。ロググループの名前に使うので、lambroll が作る関数の名前（rc-<フォルダの名前>-<env>。backend/ops/<まとまり>/<関数>/lambroll/<env>/function.json）と合わせる
  lambda_function_names = {
    for name in concat(local.ecr.step_functions, local.ecr.avatar) : name => "rc-${name}-${local.env}"
  }

  ecs = {
    # 名前は backend/ecspresso/ の定義と合わせる
    service_name_api        = "rc-api-${local.env}"
    task_family_api         = "rc-api-${local.env}"
    task_family_db_migrator = "rc-db-migrator-${local.env}"
    container_insights      = "disabled"
    log_retention_in_days   = 90
  }

  rds = {
    instance_class = "db.t4g.micro"
    # 待機を別の AZ に置く（docs/adr/0004-prd-rds-multi-az-instance.md）
    multi_az              = true
    allocated_storage     = 20
    max_allocated_storage = 100
    # 時間帯は UTC。日本時間の毎日 22:00〜22:30 にバックアップ、月曜 23:00〜23:30 にメンテナンス。
    # RDS は止まっている間はバックアップをせず、バックアップ中は止められないので、
    # scheduler の動かす時間帯（12:00〜翌 3:00）の中に置く
    backup_retention_period               = 7
    backup_window                         = "13:00-13:30"
    maintenance_window                    = "mon:14:00-mon:14:30"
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
    # avatar-uploads/ はプロフィール画像の元のファイルの一時置き場で、avatar-image の Lambda が処理の後に消す。
    # 処理まで進まなかったものと、脅威が見つかったものを1日で消す。avatars/ の作った画像は API が消すので、期限を付けない。
    # thumbnails/ と display/ の90日は、API の保存期間（backend/apps/rooms/attachments.py の RETENTION_PERIOD）と同じ
    expiration_days = {
      "attachments/"    = 1
      "avatar-uploads/" = 1
      "thumbnails/"     = 90
      "display/"        = 90
    }
    # GuardDuty がマルウェアを検査するキーの接頭辞。元のファイルを置く場所
    scan_prefixes = ["attachments/", "avatar-uploads/"]
    # 結果を知らせる Lambda が呼ぶ、API の内部向けの入口。ALB の証明書と ALLOWED_HOSTS に合うホスト名で呼ぶ
    results_api_url = "https://${local.alb_host}/api/internal/attachments/results/"
    # GuardDuty の検査の結果を知らせる Lambda が呼ぶ、API の内部向けの入口
    scan_results_api_url = "https://${local.alb_host}/api/internal/attachments/scan-results/"
    # CloudFront で止める、VPC の中からだけ呼ぶ入口
    internal_path_prefixes       = ["/api/internal/"]
    lambda_log_retention_in_days = 90
  }

  # WebSocket の配信に使う ElastiCache Serverless の使用量の上限。
  # 配信はデータを残さないので、データの量は最小の課金の単位（100 MB）に収まる
  elasticache = {
    max_data_storage_gb = 1
    max_ecpu_per_second = 5000
  }

  # AWS Backup で RDS のスナップショットを取る（docs/operations/rds-restore.md）。
  # scheduler の動かす時間帯（12:00〜翌 3:00）の中で、19:00 に始め 21:00 までに終える。
  # RDS の自動バックアップ（22:00〜22:30）と重なると、AWS Backup は自動バックアップの写しを取り、バックアップの系統が分かれる。
  # 計画が残す日数（delete_after_days）は、vault_lock の範囲に入れる
  backup = {
    schedule = {
      expression        = "cron(0 19 * * ? *)"
      timezone          = "Asia/Tokyo"
      start_window      = 60
      completion_window = 120
    }
    delete_after_days = 35
    vault_lock = {
      min_retention_days = 7
      max_retention_days = 35
    }
  }

  waf = {
    # 1つの IP から5分に2000件まで。画面は3秒ごとにメッセージを取り直すので、1つの画面で5分に約100件になる
    rate_limit = {
      limit                 = 2000
      evaluation_window_sec = 300
    }
    log_retention_in_days = 30
  }

  # 日本時間の毎日 12:00〜翌 3:00 だけ動かす。変えたときは、prd に画面を配置するワークフローが渡す VITE_SERVICE_HOURS（メンテナンスのページに出す時間帯）も変える
  scheduler = {
    timezone = "Asia/Tokyo"
    cron = {
      stop      = "cron(0 3 * * ? *)"
      start     = "cron(30 11 * * ? *)"
      start_ecs = "cron(0 12 * * ? *)"
    }
    # API のタスクを 1a と 1c に1つずつ置く。ecspresso の prd の API のサービスの定義の desiredCount と合わせる
    ecs_desired_count = 2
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
