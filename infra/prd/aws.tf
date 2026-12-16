data "aws_caller_identity" "current" {}

module "vpc" {
  source = "../modules/aws/vpc"
  env    = local.env
}

module "iam_role" {
  source = "../modules/aws/iam_role"
  env    = local.env
  ecs = {
    ecr_repository_arns = [module.ecr.arn_backend]
    api_task_secret_arns = [
      module.secrets_manager.arn_django_secret_key,
      module.secrets_manager.arn_cognito_client_secret,
      module.secrets_manager.arn_internal_token,
    ]
    api_log_group_arns           = [module.cloudwatch_log_group.arn_ecs_api]
    db_migrator_task_secret_arns = [module.rds.master_user_secret_arn, module.secrets_manager.arn_django_secret_key]
    db_migrator_log_group_arns   = [module.cloudwatch_log_group.arn_ecs_db_migrator]
    api_db_users                 = [{ resource_id = module.rds.resource_id, username = local.rds.app_username }]
    api_attachments = {
      bucket_arn        = module.s3.arn_attachments
      state_machine_arn = module.step_functions.arn_attachments
    }
    api_avatars = {
      bucket_arn   = module.s3.arn_attachments
      function_arn = module.lambda.arn_avatar_image
    }
  }
  github_deploy = {
    repository                              = local.github_repository
    owner_id                                = local.github_owner_id
    repository_id                           = local.github_repository_id
    environment                             = local.deploy_environment
    ecr_repository_arn                      = module.ecr.arn_backend
    image_tag_parameter_name                = local.image_tag_parameter_name_backend
    verified_image_tag_parameter_name       = local.verified_image_tag_parameter_name_backend
    verified_task_definition_parameter_name = local.verified_task_definition_parameter_name_backend
    ecspresso_parameter_prefix              = module.parameter_store.ecspresso_prefix
    rds_instance_arn                        = module.rds.arn
    ecs_cluster_arn                         = module.ecs.cluster_arn
    ecs_cluster_name                        = module.ecs.cluster_name
    ecs_service_names                       = [local.ecs.service_name_api]
    ecs_run_task_families                   = [local.ecs.task_family_db_migrator, local.ecs.task_family_api]
    log_group_arns                          = [module.cloudwatch_log_group.arn_ecs_db_migrator, module.cloudwatch_log_group.arn_ecs_api]
    frontend_bucket_arn                     = module.s3.arn_frontend
    cloudfront_distribution_arn             = module.cloudfront.distribution_arn
    frontend_parameter_prefix               = module.parameter_store.frontend_prefix
    lambroll_parameter_prefix               = module.parameter_store.lambroll_prefix
    lambda_ecr_repository_arns              = values(merge(module.ecr.arns_step_functions, module.ecr.arns_avatar))
    lambda_function_names                   = values(module.lambda.function_names)
  }
  malware_protection = {
    bucket_arn      = module.s3.arn_attachments
    object_prefixes = local.attachments.scan_prefixes
  }
  attachments_lambda = {
    bucket_arn = module.s3.arn_attachments
    # compress-video は自分の実行ロール（compress_video）を使う
    processing_log_group_arns = [
      for name in ["compress-image", "thumbnail-pdf"] :
      module.cloudwatch_log_group.arns_lambda[local.lambda_function_names[name]]
    ]
    internal_token_secret_arn = module.secrets_manager.arn_internal_token
  }
  attachments_state_machine = {
    bucket_arn           = module.s3.arn_attachments
    lambda_function_arns = module.lambda.arns_state_machine_functions
  }
  compress_video = {
    bucket_arn    = module.s3.arn_attachments
    log_group_arn = module.cloudwatch_log_group.arns_lambda[local.lambda_function_names["compress-video"]]
  }
  avatar_image = {
    bucket_arn    = module.s3.arn_attachments
    log_group_arn = module.cloudwatch_log_group.arns_lambda[local.lambda_function_names["avatar-image"]]
  }
  scheduler = {
    ecs_service_arns  = ["${replace(module.ecs.cluster_arn, ":cluster/", ":service/")}/${local.ecs.service_name_api}"]
    rds_instance_arns = [module.rds.arn]
    ec2_instance_arns = [module.ec2.nat_1a_arn, module.ec2.nat_1c_arn]
  }
  backup_enabled  = true
  chatbot_enabled = true
}

module "subnet" {
  source = "../modules/aws/subnet"
  env    = local.env
  vpc_id = module.vpc.realtime_chat_id
}

module "internet_gateway" {
  source = "../modules/aws/internet_gateway"
  env    = local.env
  vpc_id = module.vpc.realtime_chat_id
}

module "route_table" {
  source              = "../modules/aws/route_table"
  env                 = local.env
  vpc_id              = module.vpc.realtime_chat_id
  public_subnet_ids   = local.public_subnet_ids
  private_subnet_ids  = local.private_subnet_ids
  internet_gateway_id = module.internet_gateway.realtime_chat_id
  nat_network_interface_ids = {
    "1a" = module.ec2.primary_network_interface_id_nat_1a
    "1c" = module.ec2.primary_network_interface_id_nat_1c
  }
}

# プライベートサブネットから S3 への通信を、NAT インスタンスを通さずにゲートウェイエンドポイントに通す
module "vpc_endpoint" {
  source             = "../modules/aws/vpc_endpoint"
  env                = local.env
  vpc_id             = module.vpc.realtime_chat_id
  s3_route_table_ids = values(module.route_table.ids_private)
}

module "route53" {
  source    = "../modules/aws/route53"
  env       = local.env
  zone_name = local.base_host
  records = {
    # stg のゾーンへの委任。値は stg の output name_servers_realtime_chat で、
    # stg のゾーンを作り直すと変わるので、そのときはここも書き換える
    stg_delegation = {
      name = "stg.${local.base_host}"
      type = "NS"
      values = [
        "ns-1495.awsdns-58.org",
        "ns-462.awsdns-57.com",
        "ns-1865.awsdns-41.co.uk",
        "ns-969.awsdns-57.net",
      ]
    }
    alb = {
      name = local.alb_host
      type = "A"
      alias = {
        name                   = module.alb.dns_name
        zone_id                = module.alb.zone_id
        evaluate_target_health = true
      }
    }
    # 画面と API。CloudFront のエイリアスでは、ヘルスチェックの評価を使えない
    app = {
      name = local.app_host
      type = "A"
      alias = {
        name                   = module.cloudfront.domain_name
        zone_id                = module.cloudfront.hosted_zone_id
        evaluate_target_health = false
      }
    }
    app_ipv6 = {
      name = local.app_host
      type = "AAAA"
      alias = {
        name                   = module.cloudfront.domain_name
        zone_id                = module.cloudfront.hosted_zone_id
        evaluate_target_health = false
      }
    }
  }
}

module "acm_ap_northeast_1" {
  source      = "../modules/aws/acm"
  region      = local.region
  domain_name = local.alb_host
  zone_id     = module.route53.zone_id_realtime_chat
}

module "acm_us_east_1" {
  source                    = "../modules/aws/acm"
  region                    = "us-east-1"
  domain_name               = local.app_host
  subject_alternative_names = [local.auth_host]
  zone_id                   = module.route53.zone_id_realtime_chat
}

module "security_group" {
  source                                  = "../modules/aws/security_group"
  env                                     = local.env
  vpc_id                                  = module.vpc.realtime_chat_id
  private_subnet_cidr_blocks              = local.private_subnet_cidr_blocks
  app_enabled                             = true
  elasticache_enabled                     = true
  notify_result_enabled                   = true
  cloudfront_vpc_origin_security_group_id = module.cloudfront.vpc_origin_security_group_id
}

module "ec2" {
  source           = "../modules/aws/ec2"
  env              = local.env
  public_subnet_id = module.subnet.id_public_1a
  nat_1a = {
    iam_instance_profile = module.iam_role.instance_profile_rc_nat
    security_group_id    = module.security_group.nat_id
  }
  nat_1c = {
    ami_id               = local.nat_1c_ami_id
    subnet_id            = module.subnet.id_public_1c
    iam_instance_profile = module.iam_role.instance_profile_rc_nat
    security_group_id    = module.security_group.nat_id
  }
}

module "rds" {
  source                                = "../modules/aws/rds"
  env                                   = local.env
  subnet_ids                            = values(local.private_subnet_ids)
  security_group_ids                    = [module.security_group.rds_id]
  instance_class                        = local.rds.instance_class
  multi_az                              = local.rds.multi_az
  allocated_storage                     = local.rds.allocated_storage
  max_allocated_storage                 = local.rds.max_allocated_storage
  backup_retention_period               = local.rds.backup_retention_period
  backup_window                         = local.rds.backup_window
  maintenance_window                    = local.rds.maintenance_window
  performance_insights_retention_period = local.rds.performance_insights_retention_period
  monitoring_interval                   = local.rds.monitoring_interval
  monitoring_role_arn                   = module.iam_role.role_arn_rds_monitoring
  deletion_protection                   = local.rds.deletion_protection
}

module "backup" {
  source            = "../modules/aws/backup"
  env               = local.env
  role_arn          = module.iam_role.role_arn_backup
  rds_instance_arns = [module.rds.arn]
  schedule          = local.backup.schedule
  delete_after_days = local.backup.delete_after_days
  vault_lock        = local.backup.vault_lock
}

# WebSocket の配信（Django Channels の channel layer）に使う。夜間と休日も動かしたままにする
module "elasticache" {
  source              = "../modules/aws/elasticache"
  env                 = local.env
  subnet_ids          = values(local.private_subnet_ids)
  security_group_ids  = [module.security_group.elasticache_id]
  max_data_storage_gb = local.elasticache.max_data_storage_gb
  max_ecpu_per_second = local.elasticache.max_ecpu_per_second
}

module "ecr" {
  source                    = "../modules/aws/ecr"
  env                       = local.env
  keep_image_count          = local.ecr.keep_image_count
  keep_deployed_image_count = local.ecr.keep_deployed_image_count
  step_functions            = local.ecr.step_functions
  avatar                    = local.ecr.avatar
}

module "alb" {
  source             = "../modules/aws/alb"
  env                = local.env
  vpc_id             = module.vpc.realtime_chat_id
  subnet_ids         = values(local.private_subnet_ids)
  security_group_ids = [module.security_group.alb_id]
  certificate_arn    = module.acm_ap_northeast_1.arn
}

module "s3" {
  source                               = "../modules/aws/s3"
  env                                  = local.env
  frontend_cloudfront_distribution_arn = module.cloudfront.distribution_arn
  attachments = {
    allowed_origins = ["https://${local.app_host}"]
    expiration_days = local.attachments.expiration_days
    scan_prefixes   = local.attachments.scan_prefixes
  }
  attachments_malware_protection_role_arn = module.iam_role.role_arn_malware_protection
}

# 画面（S3）と /api/*、/ws/*（ALB）を、app_host の1つのドメインで配信する
module "cloudfront" {
  source                               = "../modules/aws/cloudfront"
  env                                  = local.env
  domain_name                          = local.app_host
  certificate_arn                      = module.acm_us_east_1.arn
  frontend_bucket_regional_domain_name = module.s3.bucket_regional_domain_name_frontend
  api_origin_domain_name               = local.alb_host
  api_alb_arn                          = module.alb.arn
  vpc_id                               = module.vpc.realtime_chat_id
  web_acl_arn                          = module.wafv2.web_acl_arn
  websocket_enabled                    = true
}

# 添付ファイルとプロフィール画像の元のファイルだけを検査する。サムネイル、表示用のファイル、作ったプロフィール画像は検査しない
module "guardduty" {
  source   = "../modules/aws/guardduty"
  env      = local.env
  role_arn = module.iam_role.role_arn_malware_protection
  s3_buckets = {
    attachments = {
      bucket_name     = module.s3.bucket_attachments
      object_prefixes = local.attachments.scan_prefixes
    }
  }
}

module "wafv2" {
  source                = "../modules/aws/wafv2"
  env                   = local.env
  rate_limit            = local.waf.rate_limit
  log_retention_in_days = local.waf.log_retention_in_days
  blocked_path_prefixes = local.attachments.internal_path_prefixes
}

module "ecs" {
  source             = "../modules/aws/ecs"
  env                = local.env
  container_insights = local.ecs.container_insights
}

# 時間外に、API のタスク、RDS、NAT インスタンスを止める。
# ECS のサービスは ecspresso が作るので、Terraform の plan はスケジュールが変えたタスク数を戻さない
module "eventbridge_scheduler" {
  source   = "../modules/aws/eventbridge_scheduler"
  env      = local.env
  role_arn = module.iam_role.role_arn_scheduler
  timezone = local.scheduler.timezone
  cron     = local.scheduler.cron
  ecs = {
    cluster_name  = module.ecs.cluster_name
    service_names = [local.ecs.service_name_api]
    desired_count = local.scheduler.ecs_desired_count
  }
  rds_instance_identifiers = [module.rds.identifier]
  ec2_instance_ids         = [module.ec2.nat_1a_id, module.ec2.nat_1c_id]
}

module "cloudwatch_log_group" {
  source                   = "../modules/aws/cloudwatch_log_group"
  env                      = local.env
  ecs_retention_in_days    = local.ecs.log_retention_in_days
  lambda_function_names    = values(local.lambda_function_names)
  lambda_retention_in_days = local.attachments.lambda_log_retention_in_days
}

# マネージドログインのカスタムドメインは、親のドメイン（app_host）の A レコードができてから作る
module "cognito" {
  source          = "../modules/aws/cognito"
  env             = local.env
  domain_name     = local.auth_host
  certificate_arn = module.acm_us_east_1.arn
  zone_id         = module.route53.zone_id_realtime_chat
  # パスは backend/apps/accounts/urls.py と合わせる
  callback_urls       = ["https://${local.app_host}/api/login/callback/"]
  logout_urls         = ["https://${local.app_host}/"]
  deletion_protection = true

  depends_on = [module.route53]
}

module "secrets_manager" {
  source                 = "../modules/aws/secrets_manager"
  env                    = local.env
  cognito_client_secret  = module.cognito.client_secret_backend
  internal_token_enabled = true
}

# Step Functions から呼ぶ、添付ファイルのサムネイルと表示用のファイルを作る関数と、結果を API に知らせる関数。
# API が同期で呼ぶ、プロフィール画像を作る関数と、GuardDuty の検査の結果を EventBridge から受けて API に知らせる関数も置く
module "lambda" {
  source                  = "../modules/aws/lambda"
  env                     = local.env
  ecr_repository_names    = merge(module.ecr.names_step_functions, module.ecr.names_avatar)
  bucket_name             = module.s3.bucket_attachments
  processing_role_arn     = module.iam_role.role_arn_attachments_processing
  compress_video_role_arn = module.iam_role.role_arn_compress_video
  avatar_image_role_arn   = module.iam_role.role_arn_avatar_image
  notify_result = {
    role_arn                  = module.iam_role.role_arn_attachments_notify_result
    subnet_ids                = values(local.private_subnet_ids)
    security_group_ids        = [module.security_group.notify_result_id]
    results_api_url           = local.attachments.results_api_url
    internal_token_secret_arn = module.secrets_manager.arn_internal_token
  }
  # SG は結果を知らせる関数と同じものを使う。どちらも内部向けの ALB に HTTPS で送るだけ
  scan_result = {
    role_arn                  = module.iam_role.role_arn_attachments_scan_result
    subnet_ids                = values(local.private_subnet_ids)
    security_group_ids        = [module.security_group.notify_result_id]
    scan_results_api_url      = local.attachments.scan_results_api_url
    internal_token_secret_arn = module.secrets_manager.arn_internal_token
    object_key_prefixes       = local.attachments.scan_prefixes
  }
}

# 開発者への通知。添付の処理の失敗を SNS のトピックに送り、Slack のチャンネルに届ける
module "sns" {
  source = "../modules/aws/sns"
  env    = local.env
}

module "eventbridge" {
  source                        = "../modules/aws/eventbridge"
  env                           = local.env
  attachments_state_machine_arn = module.step_functions.arn_attachments
  alerts_topic_arn              = module.sns.topic_arn_alerts
}

# 公開しない値。人が SSM パラメータストアに置く（docs/operations/slack-alerts.md）。
# 置く前でも plan が通るよう、パスの下をまとめて読む
data "aws_ssm_parameters_by_path" "terraform" {
  path = "/realtime-chat/terraform/"
}

locals {
  slack_parameter_names = {
    team_id    = "/realtime-chat/terraform/slack-team-id"
    channel_id = "/realtime-chat/terraform/slack-channel-id"
  }
  terraform_parameters = zipmap(data.aws_ssm_parameters_by_path.terraform.names, data.aws_ssm_parameters_by_path.terraform.values)
}

# Slack のワークスペースは、最初の1回だけ人が AWS のコンソールでつなぐ。
# ワークスペースとチャンネルの ID をパラメータに置くまでは、チャンネルの設定を作らない
module "chatbot" {
  count = alltrue([
    for name in values(local.slack_parameter_names) : contains(data.aws_ssm_parameters_by_path.terraform.names, name)
  ]) ? 1 : 0
  source           = "../modules/aws/chatbot"
  env              = local.env
  role_arn         = module.iam_role.role_arn_chatbot
  slack_team_id    = local.terraform_parameters[local.slack_parameter_names.team_id]
  slack_channel_id = local.terraform_parameters[local.slack_parameter_names.channel_id]
  sns_topic_arns   = [module.sns.topic_arn_alerts]
}

module "parameter_store" {
  source = "../modules/aws/parameter_store"
  env    = local.env
  ecspresso = {
    "ecr-repository-url-backend"          = module.ecr.repository_url_backend
    "private-subnet-id-1a"                = module.subnet.id_private_1a
    "private-subnet-id-1c"                = module.subnet.id_private_1c
    "sg-id-api"                           = module.security_group.api_id
    "sg-id-db-migrator"                   = module.security_group.db_migrator_id
    "tg-arn-api"                          = module.alb.target_group_arn_api
    "task-execution-role-arn-api"         = module.iam_role.role_arn_ecs_task_execution
    "task-execution-role-arn-db-migrator" = module.iam_role.role_arn_ecs_task_execution_db_migrator
    "task-role-arn-api"                   = module.iam_role.role_arn_ecs_task_api
    "db-host"                             = module.rds.address
    "db-port"                             = tostring(module.rds.port)
    "db-name"                             = module.rds.db_name
    "db-app-user"                         = local.rds.app_username
    "db-master-user-secret-arn"           = module.rds.master_user_secret_arn
    "django-secret-key-secret-arn"        = module.secrets_manager.arn_django_secret_key
    "cognito-issuer"                      = module.cognito.issuer
    "cognito-domain-url"                  = module.cognito.domain_url
    "cognito-client-id"                   = module.cognito.client_id_backend
    "cognito-client-secret-arn"           = module.secrets_manager.arn_cognito_client_secret
    "channel-layer-url"                   = module.elasticache.url
    "attachments-bucket"                  = module.s3.bucket_attachments
    "attachments-state-machine-arn"       = module.step_functions.arn_attachments
    "internal-token-secret-arn"           = module.secrets_manager.arn_internal_token
  }
  frontend = {
    "bucket-name"                = module.s3.bucket_frontend
    "cloudfront-distribution-id" = module.cloudfront.distribution_id
  }
  # backend/ops/<まとまり>/<関数>/lambroll/<env>/function.json が読む関数の設定。
  # function.json は値をそのまま埋め込むので、リストは JSON の配列の文字列にする
  lambroll = {
    "attachments-bucket"                      = module.s3.bucket_attachments
    "compress-image/role-arn"                 = module.iam_role.role_arn_attachments_processing
    "thumbnail-pdf/role-arn"                  = module.iam_role.role_arn_attachments_processing
    "compress-video/role-arn"                 = module.iam_role.role_arn_compress_video
    "avatar-image/role-arn"                   = module.iam_role.role_arn_avatar_image
    "notify-result/role-arn"                  = module.iam_role.role_arn_attachments_notify_result
    "notify-result/api-url"                   = local.attachments.results_api_url
    "notify-result/internal-token-secret-arn" = module.secrets_manager.arn_internal_token
    "notify-result/subnet-ids"                = jsonencode(values(local.private_subnet_ids))
    "notify-result/security-group-ids"        = jsonencode([module.security_group.notify_result_id])
    "scan-result/role-arn"                    = module.iam_role.role_arn_attachments_scan_result
    "scan-result/api-url"                     = local.attachments.scan_results_api_url
    "scan-result/internal-token-secret-arn"   = module.secrets_manager.arn_internal_token
    "scan-result/subnet-ids"                  = jsonencode(values(local.private_subnet_ids))
    "scan-result/security-group-ids"          = jsonencode([module.security_group.notify_result_id])
  }
}

# 添付ファイルを1つずつ、検査の結果と種類に合わせて処理するステートマシン
module "step_functions" {
  source     = "../modules/aws/step_functions"
  env        = local.env
  account_id = data.aws_caller_identity.current.account_id
  role_arn   = module.iam_role.role_arn_attachments_state_machine
}
