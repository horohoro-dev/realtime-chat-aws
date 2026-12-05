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
  github_deploy = {
    repository                 = local.github_repository
    branch                     = local.deploy_branch
    ecr_repository_arn         = module.ecr_backend.arn
    image_tag_parameter_name   = local.image_tag_parameter_name_backend
    ecspresso_parameter_prefix = module.ecs.ssm_parameter_prefix
    ecs_cluster_arn            = module.ecs.cluster_arn
    ecs_cluster_name           = module.ecs.cluster_name
    ecs_service_names          = [local.ecs.service_name_backend]
    ecs_run_task_families      = [local.ecs.task_family_db_migrator]
    pass_role_arns             = [module.ecs.task_execution_role_arn, module.ecs.backend_task_role_arn]
    log_group_arns             = module.ecs.log_group_arns
  }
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
  # stg は NAT インスタンスを 1a に1台だけ置き、1c のプライベートサブネットもそこから外に出す
  nat_network_interface_ids = {
    "1a" = module.ec2.primary_network_interface_id_nat_1a
    "1c" = module.ec2.primary_network_interface_id_nat_1a
  }
}

module "route53" {
  source    = "../modules/aws/route53"
  env       = local.env
  zone_name = local.base_host
  records = {
    alb = {
      name = local.alb_host
      type = "A"
      alias = {
        name                   = module.alb.dns_name
        zone_id                = module.alb.zone_id
        evaluate_target_health = true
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
}

module "rds" {
  source                                = "../modules/aws/rds"
  env                                   = local.env
  subnet_ids                            = values(local.private_subnet_ids)
  vpc_id                                = module.vpc.realtime_chat_id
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

module "ecr_backend" {
  source           = "../modules/aws/ecr"
  name             = "rc-backend-${local.env}"
  keep_image_count = local.ecr.keep_image_count
}

module "alb" {
  source            = "../modules/aws/alb"
  env               = local.env
  vpc_id            = module.vpc.realtime_chat_id
  public_subnet_ids = values(local.public_subnet_ids)
  certificate_arn   = module.acm_ap_northeast_1.arn
}

module "ecs" {
  source                     = "../modules/aws/ecs"
  env                        = local.env
  vpc_id                     = module.vpc.realtime_chat_id
  private_subnet_ids         = local.private_subnet_ids
  alb_security_group_id      = module.alb.security_group_id
  target_group_arn_backend   = module.alb.target_group_arn_backend
  ecr_repository_url_backend = module.ecr_backend.repository_url
  rds_security_group_id      = module.rds.security_group_id
  rds_master_user_secret_arn = module.rds.master_user_secret_arn
  db_host                    = module.rds.address
  db_port                    = module.rds.port
  db_name                    = module.rds.db_name
  log_retention_days         = local.ecs.log_retention_days
}
