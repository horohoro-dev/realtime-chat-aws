# Terraform の state を置くバケット。Terraform 自身の backend でもあるので、消すと state を失う
resource "aws_s3_bucket" "terraform_state" {
  bucket = "rc-terraform-${var.env}"

  tags = {
    Name = "rc-terraform-${var.env}"
  }

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_versioning" "terraform_state" {
  bucket = aws_s3_bucket.terraform_state.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "terraform_state" {
  bucket = aws_s3_bucket.terraform_state.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
    bucket_key_enabled       = true
    blocked_encryption_types = ["SSE-C"]
  }
}

resource "aws_s3_bucket_public_access_block" "terraform_state" {
  bucket = aws_s3_bucket.terraform_state.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

module "ci_log" {
  source  = "terraform-aws-modules/s3-bucket/aws"
  version = "5.17.0"

  bucket = "rc-terraform-ci-${var.env}"

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true

  attach_deny_insecure_transport_policy = true
  attach_require_latest_tls_policy      = true

  control_object_ownership = true
  object_ownership         = "BucketOwnerEnforced"

  server_side_encryption_configuration = {
    rule = {
      apply_server_side_encryption_by_default = {
        sse_algorithm = "AES256"
      }
      blocked_encryption_types = ["SSE-C"]
    }
  }

  lifecycle_rule = [
    {
      id      = "expire-plans"
      enabled = true
      filter = {
        prefix = "plans/"
      }
      expiration = {
        days = 7
      }
    },
    {
      id      = "expire-logs"
      enabled = true
      filter = {
        prefix = "logs/"
      }
      expiration = {
        days = 90
      }
    }
  ]
}