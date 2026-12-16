data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

locals {
  # キーは backend/ops/step-functions/ と backend/ops/avatar/ のフォルダの名前。関数の名前は rc-<キー>-<env>。
  # 関数は、デプロイのワークフローが lambroll deploy で作って更新する
  # （設定は backend/ops/<まとまり>/<関数>/lambroll/<env>/function.json）
  function_keys = [
    "compress-image",
    "thumbnail-pdf",
    "compress-video",
    "avatar-image",
    "notify-result",
    "scan-result",
  ]
  # 添付の処理のステートマシンが呼ぶ関数
  state_machine_function_keys = ["compress-image", "thumbnail-pdf", "compress-video", "notify-result"]
  avatar_image_function       = "avatar-image"
  scan_result_function        = "scan-result"

  # 呼び出し側は、lambroll がデプロイのたびに付け替える別名で呼ぶ
  alias = "current"

  function_names = { for key in local.function_keys : key => "rc-${key}-${var.env}" }
  function_arns = {
    for key, name in local.function_names :
    key => format(
      "arn:aws:lambda:%s:%s:function:%s",
      data.aws_region.current.region,
      data.aws_caller_identity.current.account_id,
      name,
    )
  }
  alias_arns = { for key, arn in local.function_arns : key => "${arn}:${local.alias}" }
}

# Lambda がイメージを取得する権限。このリポジトリの名前の関数と、その版と別名だけに許す
resource "aws_ecr_repository_policy" "lambda_pull" {
  for_each   = local.function_arns
  repository = var.ecr_repository_names[each.key]
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "LambdaECRImageRetrievalPolicy"
        Effect    = "Allow"
        Principal = { Service = "lambda.amazonaws.com" }
        Action    = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]
        Condition = {
          StringLike = {
            "aws:sourceArn" = [each.value, "${each.value}:*"]
          }
        }
      }
    ]
  })
}

# AWS の関数は消さずに、Terraform の管理から外す
removed {
  from = aws_lambda_function.processing

  lifecycle {
    destroy = false
  }
}

removed {
  from = aws_lambda_function.notify_result

  lifecycle {
    destroy = false
  }
}

removed {
  from = aws_lambda_function.scan_result

  lifecycle {
    destroy = false
  }
}

/************************************************************
GuardDuty の検査の結果を scan-result の関数に届ける
************************************************************/
# GuardDuty は、保護の計画の対象のバケットの検査の結果を、既定のイベントバスに出す
resource "aws_cloudwatch_event_rule" "scan_result" {
  name        = local.function_names[local.scan_result_function]
  description = "GuardDuty Malware Protection scan results of attachment and profile image originals"
  event_pattern = jsonencode({
    source        = ["aws.guardduty"]
    "detail-type" = ["GuardDuty Malware Protection Object Scan Result"]
    detail = {
      s3ObjectDetails = {
        bucketName = [var.bucket_name]
        objectKey  = [for prefix in var.scan_result_object_key_prefixes : { prefix = prefix }]
      }
    }
  })
}

# 関数は非同期で呼ばれ、例外を投げると Lambda の非同期呼び出しの再試行（既定で2回）で呼び直される
resource "aws_cloudwatch_event_target" "scan_result" {
  rule = aws_cloudwatch_event_rule.scan_result.name
  arn  = local.alias_arns[local.scan_result_function]
}

# 許可は別名に付けるので、別名がない環境では作れない。新しい環境では、apply、デプロイ、もう一度 apply の順にする
# （docs/operations/terraform-local.md）
resource "aws_lambda_permission" "scan_result_from_eventbridge" {
  statement_id  = "AllowGuardDutyScanResultRule"
  action        = "lambda:InvokeFunction"
  function_name = local.function_names[local.scan_result_function]
  qualifier     = local.alias
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.scan_result.arn

  # 別名の許可は関数の許可とは別のポリシーに入るので、作り直すときは新しい許可を先に作る
  lifecycle {
    create_before_destroy = true
  }
}
