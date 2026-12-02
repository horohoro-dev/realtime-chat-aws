module "vpc" {
  source = "../modules/aws/vpc"
  env    = local.env
}

module "ci_log_bucket" {
  source = "../modules/aws/ci_log_bucket"
  env    = local.env
}
