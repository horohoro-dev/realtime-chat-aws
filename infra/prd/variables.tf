locals {
  env       = "prd"
  region    = "ap-northeast-1"
  base_host = "horohoro-dev-rc.com"
  # 画面と API（CloudFront）、Cognito のカスタムドメイン、ALB（CloudFront のオリジン）のホスト名
  app_host  = local.base_host
  auth_host = "auth.${local.base_host}"
  alb_host  = "alb.${local.base_host}"

  # HCP Terraform の組織、プロジェクト、ワークスペース
  hcp_organization = "horohoro-dev"
  hcp_project      = "realtime-chat"
  hcp_workspace    = "realtime-chat-${local.env}"

  # 1c の NAT インスタンスの AMI。1a から作った AMI で、NAT の設定（IP 転送、iptables）を含む
  nat_1c_ami_id = "ami-0fcea072e58e324c4"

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
