# infra/stg と infra/prd の state を置く S3 のバケット。
# 環境は Terraform のワークスペースの名前（stg か prd）で決め、その環境のアカウントの認証情報で apply する。
# このルートの state は手元（terraform.tfstate.d/<ワークスペース>/）に置く。
# 手順は docs/operations/terraform-local.md にある
locals {
  env    = terraform.workspace
  bucket = "horohoro-dev-rc-tfstate-${local.env}"
}

# 認証情報のアカウントが、ワークスペースの環境のものかを確かめる。
# その環境の VPC（infra/modules/aws/vpc が作る）があるアカウントだけで apply できる
data "aws_vpcs" "env" {
  tags = {
    Name = "realtime-chat-${local.env}"
  }
}

# state には秘密の値が入る。読める主体は IAM の権限で限り、バケットは AWS が管理する鍵（SSE-S3）で暗号化する
#trivy:ignore:AWS-0132
resource "aws_s3_bucket" "tfstate" {
  bucket = local.bucket

  tags = {
    Name = local.bucket
  }

  lifecycle {
    prevent_destroy = true

    precondition {
      condition     = contains(["stg", "prd"], local.env)
      error_message = "ワークスペースを stg か prd にする（terraform workspace select stg）。"
    }

    precondition {
      condition     = length(data.aws_vpcs.env.ids) == 1
      error_message = "認証情報のアカウントに VPC realtime-chat-${local.env} がない。${local.env} のアカウントの認証情報で動かす。"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "tfstate" {
  bucket                  = aws_s3_bucket.tfstate.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "tfstate" {
  bucket = aws_s3_bucket.tfstate.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

# 前の版の state から戻せるように、版を残す
resource "aws_s3_bucket_versioning" "tfstate" {
  bucket = aws_s3_bucket.tfstate.id
  versioning_configuration {
    status = "Enabled"
  }
}

#trivy:ignore:AWS-0132
resource "aws_s3_bucket_server_side_encryption_configuration" "tfstate" {
  bucket = aws_s3_bucket.tfstate.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# state は apply のたびに書き換わる。古い版は 90 日で消す
resource "aws_s3_bucket_lifecycle_configuration" "tfstate" {
  bucket = aws_s3_bucket.tfstate.id

  rule {
    id     = "expire-noncurrent-versions"
    status = "Enabled"
    filter {}

    noncurrent_version_expiration {
      noncurrent_days = 90
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }

  depends_on = [aws_s3_bucket_versioning.tfstate]
}

resource "aws_s3_bucket_policy" "tfstate" {
  bucket = aws_s3_bucket.tfstate.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "DenyInsecureTransport"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:*"
        Resource  = [aws_s3_bucket.tfstate.arn, "${aws_s3_bucket.tfstate.arn}/*"]
        Condition = {
          Bool = { "aws:SecureTransport" = "false" }
        }
      },
    ]
  })

  depends_on = [aws_s3_bucket_public_access_block.tfstate]
}
