module "ci_log" {
  source  = "terraform-aws-modules/s3-bucket/aws"
  version = "5.17.0"

  bucket = "rc-terraform-ci-${var.env}"

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true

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

resource "aws_s3_bucket_policy" "ci_log" {
  bucket = module.ci_log.s3_bucket_id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "DenyInsecureTransport"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:*"
        Resource = [
          module.ci_log.s3_bucket_arn,
          "${module.ci_log.s3_bucket_arn}/*",
        ]
        Condition = {
          Bool = {
            "aws:SecureTransport" = "false"
          }
        }
      }
    ]
  })

  # パブリックアクセスのブロックより先にポリシーを付けると、S3 がポリシーの付与を拒むことがある
  depends_on = [module.ci_log]
}

moved {
  from = aws_s3_bucket.ci_log
  to   = module.ci_log.aws_s3_bucket.this[0]
}

moved {
  from = aws_s3_bucket_public_access_block.ci_log
  to   = module.ci_log.aws_s3_bucket_public_access_block.this[0]
}

moved {
  from = aws_s3_bucket_ownership_controls.ci_log
  to   = module.ci_log.aws_s3_bucket_ownership_controls.this[0]
}

moved {
  from = aws_s3_bucket_server_side_encryption_configuration.ci_log
  to   = module.ci_log.aws_s3_bucket_server_side_encryption_configuration.this[0]
}

moved {
  from = aws_s3_bucket_lifecycle_configuration.ci_log
  to   = module.ci_log.aws_s3_bucket_lifecycle_configuration.this[0]
}