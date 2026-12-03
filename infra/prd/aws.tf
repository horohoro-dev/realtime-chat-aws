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
  github_branch        = "main"
  tfstate_bucket       = "rc-terraform-prd"
  tfstate_key          = "main.tfstate"
  ci_bucket_arn        = module.s3.ci_bucket_arn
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

import {
  to = module.s3.aws_s3_bucket.terraform_state
  id = "rc-terraform-prd"
}

import {
  to = module.s3.aws_s3_bucket_versioning.terraform_state
  id = "rc-terraform-prd"
}

import {
  to = module.s3.aws_s3_bucket_server_side_encryption_configuration.terraform_state
  id = "rc-terraform-prd"
}

import {
  to = module.s3.aws_s3_bucket_public_access_block.terraform_state
  id = "rc-terraform-prd"
}
