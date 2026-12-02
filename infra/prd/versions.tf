terraform {
  required_version = "~> 1.17.2" // 1.17.2 以上 1.18.0 未満 を許容

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.44.0" // 6.44.0 以上 6.45.0 未満 を許容
    }
  }
}

provider "aws" {
  region  = "ap-northeast-1"
  profile = "rc-terraform-prd"

  default_tags {
    tags = {
      Env = "prd"
    }
  }
}
