# state は stg のアカウントの S3 のバケットに置く。バケットは人がコンソールで作り、
# modules/aws/s3 の aws_s3_bucket.tfstate として import して管理する。
# plan と apply は手元から、stg のアカウントの認証情報で動かす（docs/operations/terraform-local.md）
terraform {
  backend "s3" {
    bucket       = "rc-tfstate-stg"
    key          = "stg/terraform.tfstate"
    region       = "ap-northeast-1"
    encrypt      = true
    use_lockfile = true
  }
}
