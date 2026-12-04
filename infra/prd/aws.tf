module "vpc" {
  source = "../modules/aws/vpc"
  env    = local.env
}

module "iam_role" {
  source           = "../modules/aws/iam_role"
  env              = local.env
  hcp_organization = local.hcp_organization
  hcp_project      = local.hcp_project
  hcp_workspace    = local.hcp_workspace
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

module "ec2" {
  source           = "../modules/aws/ec2"
  env              = local.env
  public_subnet_id = module.subnet.id_public_1a
  nat_1a = {
    iam_instance_profile = module.iam_role.instance_profile_rc_nat
    security_group_id    = module.security_group.nat_id
  }
  # 1c は 1a から作った AMI（NAT の設定を含む）から起動している
  nat_1c = {
    ami_id               = "ami-0fcea072e58e324c4"
    subnet_id            = module.subnet.id_public_1c
    iam_instance_profile = module.iam_role.instance_profile_rc_nat
    security_group_id    = module.security_group.nat_id
  }
}

import {
  to = module.ec2.aws_instance.nat_1a
  id = "i-0ad660d1acd3beb98"
}

import {
  to = module.ec2.aws_instance.nat_1c[0]
  id = "i-08db1cbea26209f3b"
}
