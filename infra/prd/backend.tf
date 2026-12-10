# state は prd のアカウントの S3 のバケットに置く。バケットは人がコンソールで作り、
# aws.tf の module.tfstate_bucket に import して管理する。
# plan と apply は手元から、prd のアカウントの認証情報で動かす（docs/operations/terraform-local.md）
terraform {
  backend "s3" {
    bucket       = "horohoro-dev-rc-tfstate-prd"
    key          = "prd/terraform.tfstate"
    region       = "ap-northeast-1"
    encrypt      = true
    use_lockfile = true
  }
}
