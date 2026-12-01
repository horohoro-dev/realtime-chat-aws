data "aws_caller_identity" "current" {}

locals {
  env        = "prd"
  account_id = data.aws_caller_identity.current.account_id
  region     = "ap-northeast-1"
}
