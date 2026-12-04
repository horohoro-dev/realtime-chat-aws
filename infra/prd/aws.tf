module "vpc" {
  source = "../modules/aws/vpc"
  env    = local.env
}

module "s3" {
  source = "../modules/aws/s3"
  env    = local.env
}

module "iam_role" {
  source               = "../modules/aws/iam_role"
  env                  = local.env
  github_repository    = local.github_repository
  github_owner_id      = local.github_owner_id
  github_repository_id = local.github_repository_id
  github_branch        = local.github_branch
  tfstate_bucket       = local.tfstate_bucket
  tfstate_key          = local.tfstate_key
  ci_bucket_arn        = module.s3.ci_bucket_arn
  hcp_organization     = local.hcp_organization
  hcp_project          = local.hcp_project
  hcp_workspace        = local.hcp_workspace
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
  source                     = "../modules/aws/security_group"
  env                        = local.env
  vpc_id                     = module.vpc.realtime_chat_id
  private_subnet_cidr_blocks = local.private_subnet_cidr_blocks
}
