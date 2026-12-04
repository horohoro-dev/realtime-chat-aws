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
