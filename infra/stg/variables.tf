locals {
  env       = "stg"
  region    = "ap-northeast-1"
  base_host = "stg.horohoro-dev-rc.com"
  # 画面と API（CloudFront）、Cognito のカスタムドメイン、ALB（CloudFront のオリジン）のホスト名
  app_host  = local.base_host
  auth_host = "auth.${local.base_host}"
  alb_host  = "alb.${local.base_host}"

  # GitHub のリポジトリ。ID は API の repos/<owner>/<repo> の .owner.id と .id で分かる
  github_repository    = "horohoro-dev/realtime-chat-aws"
  github_owner_id      = 246857510
  github_repository_id = 1471770363
  github_branch        = "develop"

  # tfstate の置き場所。backend.tf には locals を使えないので、同じ値を backend.tf にも書く
  tfstate_bucket = "rc-terraform-${local.env}"
  tfstate_key    = "main.tfstate"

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
