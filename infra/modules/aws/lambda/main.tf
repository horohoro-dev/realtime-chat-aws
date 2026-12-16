data "aws_caller_identity" "current" {}
data "aws_region" "current" {}

locals {
  # キーは backend/ops/step-functions/ と backend/ops/avatar/ のフォルダの名前。関数の名前は rc-<キー>-<env>
  # ephemeral_storage は /tmp の大きさ（MB）
  processing_functions = {
    compress-image = {
      role_arn          = var.processing_role_arn
      memory_size       = 2048
      timeout           = 60
      ephemeral_storage = 512
    }
    thumbnail-pdf = {
      role_arn          = var.processing_role_arn
      memory_size       = 1024
      timeout           = 60
      ephemeral_storage = 512
    }
    # このアカウントでは、Lambda の関数のメモリの上限が 3008 MB（Service Quotas で上げられる）。
    # 3008 MB で、Lambda は約 1.7 vCPU を割り当てる。時間の上限は Lambda の上限（900 秒）で、
    # compress.FFMPEG_TIMEOUT_SECONDS はこれより短い。
    # /tmp には、元の動画（100 MB まで）と圧縮した動画を置く。圧縮した動画は約 2.6 Mbps なので、
    # 元の動画よりビットレートの低い動画では元より大きくなる
    compress-video = {
      role_arn          = var.compress_video_role_arn
      memory_size       = 3008
      timeout           = 900
      ephemeral_storage = 2048
    }
    # プロフィール画像を作る。API が同期で呼び、Step Functions からは呼ばない
    avatar-image = {
      role_arn          = var.avatar_image_role_arn
      memory_size       = 1024
      timeout           = 30
      ephemeral_storage = 512
    }
  }
  avatar_image_function  = "avatar-image"
  notify_result_function = "notify-result"
  scan_result_function   = "scan-result"
  function_keys = concat(
    keys(local.processing_functions),
    [local.notify_result_function, local.scan_result_function],
  )

  function_names = { for key in local.function_keys : key => "rc-${key}-${var.env}" }
  function_arn_prefix = format(
    "arn:aws:lambda:%s:%s:function:",
    data.aws_region.current.region,
    data.aws_caller_identity.current.account_id,
  )
}

# 関数を作るときだけ、ECR にある最も新しいイメージを使う。
# その後のイメージの更新は、デプロイのワークフロー（.github/workflows/deploy-step-functions-<env>.yml、deploy-avatar-<env>.yml）が
# lambroll deploy で行うので、関数の image_uri の変化は無視する。
# lambroll の設定（backend/ops/<まとまり>/<関数>/lambroll/<env>/function.json）は、ここと同じ設定にする
data "aws_ecr_image" "initial" {
  for_each        = local.function_names
  repository_name = var.ecr_repository_names[each.key]
  most_recent     = true
}

# Lambda がイメージを取得する権限。このリポジトリの名前の関数だけに許す
resource "aws_ecr_repository_policy" "lambda_pull" {
  for_each   = local.function_names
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
            "aws:sourceArn" = ["${local.function_arn_prefix}${each.value}", "${local.function_arn_prefix}${each.value}:*"]
          }
        }
      }
    ]
  })
}

/************************************************************
添付のサムネイルと表示用のファイル、プロフィール画像を作る関数（VPC の外）
************************************************************/
resource "aws_lambda_function" "processing" {
  for_each      = local.processing_functions
  function_name = local.function_names[each.key]
  role          = each.value.role_arn
  package_type  = "Image"
  image_uri     = data.aws_ecr_image.initial[each.key].image_uri
  architectures = ["x86_64"]
  memory_size   = each.value.memory_size
  timeout       = each.value.timeout

  ephemeral_storage {
    size = each.value.ephemeral_storage
  }

  # compress-video の FFMPEG_PATH は、イメージの ENV の値を使う
  environment {
    variables = {
      ATTACHMENTS_BUCKET = var.bucket_name
    }
  }

  lifecycle {
    ignore_changes = [image_uri]
  }

  depends_on = [aws_ecr_repository_policy.lambda_pull]
}

/************************************************************
結果を API に知らせる関数（VPC の中）
************************************************************/
# 内部向けの ALB に HTTPS で送り、トークンは NAT インスタンスを通して Secrets Manager から読む
resource "aws_lambda_function" "notify_result" {
  function_name = local.function_names[local.notify_result_function]
  role          = var.notify_result.role_arn
  package_type  = "Image"
  image_uri     = data.aws_ecr_image.initial[local.notify_result_function].image_uri
  architectures = ["x86_64"]
  memory_size   = 256
  # Secrets Manager の読み取りと、API への送信（接続 5 秒、応答 10 秒）が終わる長さ
  timeout = 30

  vpc_config {
    subnet_ids         = var.notify_result.subnet_ids
    security_group_ids = var.notify_result.security_group_ids
  }

  environment {
    variables = {
      RESULTS_API_URL          = var.notify_result.results_api_url
      INTERNAL_TOKEN_SECRET_ID = var.notify_result.internal_token_secret_arn
    }
  }

  lifecycle {
    ignore_changes = [image_uri]
  }

  depends_on = [aws_ecr_repository_policy.lambda_pull]
}

/************************************************************
GuardDuty の検査の結果を API に知らせる関数（VPC の中）
************************************************************/
# GuardDuty の S3 のマルウェア検査の結果のイベントを、EventBridge のルールから非同期で受ける。
# 例外を投げると、Lambda の非同期呼び出しの再試行（既定で2回）で呼び直される
resource "aws_lambda_function" "scan_result" {
  function_name = local.function_names[local.scan_result_function]
  role          = var.scan_result.role_arn
  package_type  = "Image"
  image_uri     = data.aws_ecr_image.initial[local.scan_result_function].image_uri
  architectures = ["x86_64"]
  memory_size   = 256
  # Secrets Manager の読み取りと、API への送信（接続 5 秒、応答 10 秒）が終わる長さ
  timeout = 30

  vpc_config {
    subnet_ids         = var.scan_result.subnet_ids
    security_group_ids = var.scan_result.security_group_ids
  }

  environment {
    variables = {
      SCAN_RESULTS_API_URL     = var.scan_result.scan_results_api_url
      INTERNAL_TOKEN_SECRET_ID = var.scan_result.internal_token_secret_arn
    }
  }

  lifecycle {
    ignore_changes = [image_uri]
  }

  depends_on = [aws_ecr_repository_policy.lambda_pull]
}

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
        objectKey  = [for prefix in var.scan_result.object_key_prefixes : { prefix = prefix }]
      }
    }
  })
}

resource "aws_cloudwatch_event_target" "scan_result" {
  rule = aws_cloudwatch_event_rule.scan_result.name
  arn  = aws_lambda_function.scan_result.arn
}

resource "aws_lambda_permission" "scan_result_from_eventbridge" {
  statement_id  = "AllowGuardDutyScanResultRule"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.scan_result.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.scan_result.arn
}
