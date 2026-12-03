module "terraform_state" {
  source  = "terraform-aws-modules/s3-bucket/aws"
  version = "5.17.0"

  bucket = "rc-terraform-${var.env}"

  versioning = {
    enabled = true
  }

  server_side_encryption_configuration = {
    rule = {
      apply_server_side_encryption_by_default = {
        sse_algorithm = "AES256"
      }
      bucket_key_enabled       = true
      blocked_encryption_types = ["SSE-C"]
    }
  }

  tags = {
    Name = "cp-shogo-yamamoto-config-${var.env}"
  }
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