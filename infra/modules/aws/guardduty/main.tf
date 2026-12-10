# バケットごとの保護の計画は、GuardDuty のディテクターを有効にしなくても動く。
# その場合は検知の結果（finding）を作らず、検査の結果はオブジェクトのタグ（GuardDutyMalwareScanStatus）と EventBridge で受け取る
resource "aws_guardduty_malware_protection_plan" "s3" {
  for_each = var.s3_buckets
  role     = var.role_arn

  protected_resource {
    s3_bucket {
      bucket_name     = each.value.bucket_name
      object_prefixes = each.value.object_prefixes
    }
  }

  actions {
    tagging {
      status = "ENABLED"
    }
  }

  tags = {
    Name = "rc-${each.key}-${var.env}"
  }
}
