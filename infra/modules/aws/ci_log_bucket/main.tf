resource "aws_s3_bucket" "ci_log" {
  bucket = "rc-terraform-ci-${var.env}"
}

resource "aws_s3_bucket_public_access_block" "ci_log" {
  bucket = aws_s3_bucket.ci_log.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "ci_log" {
  bucket = aws_s3_bucket.ci_log.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "ci_log" {
  bucket = aws_s3_bucket.ci_log.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "ci_log" {
  bucket = aws_s3_bucket.ci_log.id

  rule {
    id     = "expire-plans"
    status = "Enabled"

    filter {
      prefix = "plans/"
    }

    expiration {
      days = 7
    }
  }

  rule {
    id     = "expire-logs"
    status = "Enabled"

    filter {
      prefix = "logs/"
    }

    expiration {
      days = 90
    }
  }
}

data "aws_iam_policy_document" "ci_log" {
  statement {
    sid     = "DenyInsecureTransport"
    effect  = "Deny"
    actions = ["s3:*"]
    resources = [
      aws_s3_bucket.ci_log.arn,
      "${aws_s3_bucket.ci_log.arn}/*",
    ]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "ci_log" {
  bucket = aws_s3_bucket.ci_log.id
  policy = data.aws_iam_policy_document.ci_log.json

  # パブリックアクセスのブロックより先にポリシーを付けると、S3 がポリシーの付与を拒むことがある
  depends_on = [aws_s3_bucket_public_access_block.ci_log]
}
