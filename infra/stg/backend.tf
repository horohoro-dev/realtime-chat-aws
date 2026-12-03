terraform {
  backend "s3" {
    bucket       = "rc-terraform-stg"
    key          = "main.tfstate"
    region       = "ap-northeast-1"
    use_lockfile = true
  }
}
