# state は stg のアカウントの S3 のバケットに置く。バケットは infra/bootstrap が作る。
# plan と apply は手元から、stg のアカウントの認証情報で動かす（docs/operations/terraform-local.md）
terraform {
  backend "s3" {
    bucket       = "horohoro-dev-rc-tfstate-stg"
    key          = "stg/terraform.tfstate"
    region       = "ap-northeast-1"
    encrypt      = true
    use_lockfile = true
  }
}
