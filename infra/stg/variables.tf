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

  rds = {
    instance_class        = "db.t4g.micro"
    multi_az              = false
    allocated_storage     = 20
    max_allocated_storage = 100
    # 時間帯は UTC。日本時間の毎日 3:00〜3:30 にバックアップ、月曜 4:00〜4:30 にメンテナンス
    backup_retention_period               = 7
    backup_window                         = "18:00-18:30"
    maintenance_window                    = "sun:19:00-sun:19:30"
    performance_insights_retention_period = 7
    monitoring_interval                   = 60
    deletion_protection                   = true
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
