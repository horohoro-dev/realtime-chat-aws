terraform {
  backend "s3" {
    bucket  = "rc-terraform-prd"
    key     = "main.tfstate"
    region  = "ap-northeast-1"
    profile = "rc-terraform-prd"
  }
}
