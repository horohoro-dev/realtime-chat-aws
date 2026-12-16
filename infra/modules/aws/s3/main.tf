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
# Terraform の操作でバケットごと消さないよう、prevent_destroy を付ける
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

# 接頭辞ごとに、オブジェクトを作ってから決まった日数で消す
resource "aws_s3_bucket_lifecycle_configuration" "attachments" {
  count  = local.attachments_enabled ? 1 : 0
  bucket = aws_s3_bucket.attachments[0].id

  dynamic "rule" {
    for_each = var.attachments.expiration_days
    content {
      id     = "expire-${trimsuffix(rule.key, "/")}"
      status = "Enabled"
      filter {
        prefix = rule.key
      }
      expiration {
        days = rule.value
      }
    }
  }
}

# 元のファイルは利用者に渡さない。添付の元のファイルは、Step Functions が検査の結果を確かめた後に、処理の Lambda、
# 動画の圧縮の ECS のタスク、PDF の写しだけが読む。プロフィール画像の元のファイルは、API が検査の結果を確かめた後に、
# avatar-image の Lambda だけが読む。
# 送った本人は、署名付き POST の期限の間なら、検査の後でも同じキーのファイルを差し替えられる。
# 差し替えたファイルは GuardDuty が検査し直してタグを付け直すので、タグ GuardDutyMalwareScanStatus が
# NO_THREATS_FOUND でない元のファイルは、だれにも読ませない。
# タグがないときも StringNotEquals に当たり、拒まれる。
# GuardDuty の検査のロールは、タグを付ける前に読むので外す。
# HeadObject の権限は s3:GetObject なので、HeadObject も拒まれる。
# タグ GuardDutyMalwareScanStatus は GuardDuty の検査のロールだけが付けられる。
# ほかの主体が付けると、検査していないファイルを読めるようになるため
resource "aws_s3_bucket_policy" "attachments" {
  count  = local.attachments_enabled ? 1 : 0
  bucket = aws_s3_bucket.attachments[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "DenyReadUnlessScanClean"
        Effect    = "Deny"
        Principal = "*"
        Action    = ["s3:GetObject", "s3:GetObjectVersion"]
        Resource  = [for prefix in var.attachments.scan_prefixes : "${aws_s3_bucket.attachments[0].arn}/${prefix}*"]
        Condition = {
          StringNotEquals = { "s3:ExistingObjectTag/GuardDutyMalwareScanStatus" = "NO_THREATS_FOUND" }
          ArnNotEquals    = { "aws:PrincipalArn" = var.attachments_malware_protection_role_arn }
        }
      },
      {
        Sid       = "OnlyGuardDutyCanTagScanStatus"
        Effect    = "Deny"
        Principal = "*"
        Action    = ["s3:PutObject", "s3:PutObjectTagging", "s3:PutObjectVersionTagging"]
        Resource  = [for prefix in var.attachments.scan_prefixes : "${aws_s3_bucket.attachments[0].arn}/${prefix}*"]
        Condition = {
          "ForAnyValue:StringEquals" = { "s3:RequestObjectTagKeys" = "GuardDutyMalwareScanStatus" }
          ArnNotEquals               = { "aws:PrincipalArn" = var.attachments_malware_protection_role_arn }
        }
      },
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

  lifecycle {
    precondition {
      condition     = var.attachments_malware_protection_role_arn != null
      error_message = "添付ファイルのバケットを作るときは、attachments_malware_protection_role_arn を渡す。"
    }
  }

  depends_on = [aws_s3_bucket_public_access_block.attachments]
}

/************************************************************
Terraform の state のバケット
************************************************************/
# infra/<環境>/backend.tf の bucket と同じ名前にする。
# backend はこのバケットを init のときに読むので、バケットは人がコンソールで先に作り、import で取り込む
# （docs/operations/terraform-local.md）。
# state には秘密の値が入る。読める主体は IAM の権限で限り、AWS が管理する鍵（SSE-S3）で暗号化する
#trivy:ignore:AWS-0132
resource "aws_s3_bucket" "tfstate" {
  bucket = "rc-tfstate-${var.env}"

  tags = {
    Name = "rc-tfstate-${var.env}"
  }

  lifecycle {
    prevent_destroy = true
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
