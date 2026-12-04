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
  github_repository    = "horohoro-dev/realtime-chat-aws"
  github_owner_id      = 246857510
  github_repository_id = 1471770363
  github_branch        = "develop"
  tfstate_bucket       = "rc-terraform-stg"
  tfstate_key          = "main.tfstate"
  ci_bucket_arn        = module.s3.ci_bucket_arn
}

module "hcp_terraform_role" {
  source           = "../modules/aws/hcp_terraform_role"
  env              = local.env
  hcp_organization = "horohoro-dev"
  hcp_project      = "realtime-chat"
  hcp_workspace    = "realtime-chat-stg"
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
