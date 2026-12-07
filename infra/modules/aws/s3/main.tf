locals {
  attachments_enabled = var.attachments != null
}

/************************************************************
フロントエンド（画面のビルドの結果）のバケット
************************************************************/
resource "aws_s3_bucket" "frontend" {
  bucket_prefix = "rc-frontend-${var.env}-"

  tags = {
    Name = "rc-frontend-${var.env}"
  }
}

resource "aws_s3_bucket_public_access_block" "frontend" {
  bucket                  = aws_s3_bucket.frontend.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "frontend" {
  bucket = aws_s3_bucket.frontend.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

# 中身は、ブラウザに配る画面のファイルで、秘密の値を含まない。
# CloudFront の OAC から読ませるので、AWS が管理する鍵（SSE-S3）で暗号化する
#trivy:ignore:AWS-0132
resource "aws_s3_bucket_server_side_encryption_configuration" "frontend" {
  bucket = aws_s3_bucket.frontend.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# CloudFront のディストリビューション1つからだけ、オブジェクトを読ませる。
# s3:ListBucket を許さないので、ないオブジェクトを読むと S3 は 403 を返す
resource "aws_s3_bucket_policy" "frontend" {
  bucket = aws_s3_bucket.frontend.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "CloudFrontRead"
        Effect    = "Allow"
        Principal = { Service = "cloudfront.amazonaws.com" }
        Action    = "s3:GetObject"
        Resource  = "${aws_s3_bucket.frontend.arn}/*"
        Condition = {
          StringEquals = { "AWS:SourceArn" = var.frontend_cloudfront_distribution_arn }
        }
      },
      {
        Sid       = "DenyInsecureTransport"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:*"
        Resource  = [aws_s3_bucket.frontend.arn, "${aws_s3_bucket.frontend.arn}/*"]
        Condition = {
          Bool = { "aws:SecureTransport" = "false" }
        }
      },
    ]
  })

  depends_on = [aws_s3_bucket_public_access_block.frontend]
}

/************************************************************
添付ファイルのバケット
************************************************************/
# 添付を消す機能はなく、オブジェクトはライフサイクルで消える。
# 誤って消しうるのは Terraform の操作だけなので、バックアップを取らずに prevent_destroy で防ぐ
resource "aws_s3_bucket" "attachments" {
  count  = local.attachments_enabled ? 1 : 0
  bucket = "rc-attachments-${var.env}"

  tags = {
    Name = "rc-attachments-${var.env}"
  }

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_public_access_block" "attachments" {
  count                   = local.attachments_enabled ? 1 : 0
  bucket                  = aws_s3_bucket.attachments[0].id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "attachments" {
  count  = local.attachments_enabled ? 1 : 0
  bucket = aws_s3_bucket.attachments[0].id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

# アプリは署名付き URL でオブジェクトを読み書きさせるので、利用者が鍵の権限を持つ必要のない SSE-S3 で暗号化する
#trivy:ignore:AWS-0132
resource "aws_s3_bucket_server_side_encryption_configuration" "attachments" {
  count  = local.attachments_enabled ? 1 : 0
  bucket = aws_s3_bucket.attachments[0].id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# ブラウザが署名付き POST でアップロードする。
# サムネイルと表示用のファイルは <img> と <video> で読むので、GET は許さない
resource "aws_s3_bucket_cors_configuration" "attachments" {
  count  = local.attachments_enabled ? 1 : 0
  bucket = aws_s3_bucket.attachments[0].id
  cors_rule {
    allowed_methods = ["POST"]
    allowed_origins = var.attachments.allowed_origins
  }
}

# 元のファイル、サムネイル、表示用のファイルのすべてを、作ってから決まった日数で消す
resource "aws_s3_bucket_lifecycle_configuration" "attachments" {
  count  = local.attachments_enabled ? 1 : 0
  bucket = aws_s3_bucket.attachments[0].id
  rule {
    id     = "expire-all-objects"
    status = "Enabled"
    filter {}
    expiration {
      days = var.attachments.expiration_days
    }
  }
}

resource "aws_s3_bucket_policy" "attachments" {
  count  = local.attachments_enabled ? 1 : 0
  bucket = aws_s3_bucket.attachments[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "DenyInsecureTransport"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:*"
        Resource  = [aws_s3_bucket.attachments[0].arn, "${aws_s3_bucket.attachments[0].arn}/*"]
        Condition = {
          Bool = { "aws:SecureTransport" = "false" }
        }
      },
    ]
  })

  depends_on = [aws_s3_bucket_public_access_block.attachments]
}
