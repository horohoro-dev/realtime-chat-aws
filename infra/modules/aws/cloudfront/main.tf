/************************************************************
画面と API を1つのドメインで配信するディストリビューション
************************************************************/
# AWS が用意するポリシー。名前で引く
data "aws_cloudfront_cache_policy" "caching_optimized" {
  name = "Managed-CachingOptimized"
}

data "aws_cloudfront_cache_policy" "caching_disabled" {
  name = "Managed-CachingDisabled"
}

# ビューアーのヘッダー、Cookie、クエリ文字列をすべてオリジンに送る。
# Host はオリジンのドメイン名になり、ALB の証明書と Django の ALLOWED_HOSTS に合う
data "aws_cloudfront_origin_request_policy" "all_viewer_except_host_header" {
  name = "Managed-AllViewerExceptHostHeader"
}

data "aws_cloudfront_response_headers_policy" "security_headers" {
  name = "Managed-SecurityHeadersPolicy"
}

locals {
  origin_id_frontend = "frontend-s3"
  origin_id_api      = "api-alb"
}

resource "aws_cloudfront_origin_access_control" "frontend" {
  name                              = "rc-frontend-${var.env}"
  description                       = "Reads the frontend bucket"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

resource "aws_cloudfront_function" "spa_index" {
  name    = "rc-spa-index-${var.env}"
  runtime = "cloudfront-js-2.0"
  comment = "Returns index.html for application URLs"
  publish = true
  code    = file("${path.module}/functions/spa-index.js")
}

/************************************************************
API の内部向けの ALB に、VPC の中からつなぐオリジン
************************************************************/
# 作ると、CloudFront が ALB のサブネットに ENI を置き、VPC に SG（CloudFront-VPCOrigins-Service-SG）を作る。作り終えるまで最大15分かかる
resource "aws_cloudfront_vpc_origin" "api" {
  vpc_origin_endpoint_config {
    name                   = "rc-api-${var.env}"
    arn                    = var.api_alb_arn
    http_port              = 80
    https_port             = 443
    origin_protocol_policy = "https-only"

    origin_ssl_protocols {
      items    = ["TLSv1.2"]
      quantity = 1
    }
  }

  tags = {
    Name = "rc-api-${var.env}"
  }
}

# SG は VPC オリジンを作ったあとにできるので、VPC オリジンの後に読む
data "aws_security_group" "vpc_origin" {
  vpc_id = var.vpc_id

  filter {
    name   = "group-name"
    values = ["CloudFront-VPCOrigins-Service-SG"]
  }

  depends_on = [aws_cloudfront_vpc_origin.api]
}

# アクセスログは、置く先の S3 のバケットを用意していないので出さない
#trivy:ignore:AWS-0010
resource "aws_cloudfront_distribution" "main" {
  enabled             = true
  comment             = "rc-${var.env}"
  web_acl_id          = var.web_acl_arn
  aliases             = [var.domain_name]
  default_root_object = "index.html"
  http_version        = "http2and3"
  is_ipv6_enabled     = true
  # 日本の利用者に近いエッジを含む、北米、欧州、アジアの価格帯
  price_class = "PriceClass_200"

  origin {
    origin_id                = local.origin_id_frontend
    domain_name              = var.frontend_bucket_regional_domain_name
    origin_access_control_id = aws_cloudfront_origin_access_control.frontend.id
  }

  # domain_name は、ALB に送る Host と、TLS の SNI になる。ALB の証明書と Django の ALLOWED_HOSTS に合わせる
  origin {
    origin_id   = local.origin_id_api
    domain_name = var.api_origin_domain_name

    vpc_origin_config {
      vpc_origin_id = aws_cloudfront_vpc_origin.api.id
    }
  }

  # 画面のファイル。オブジェクトの Cache-Control に従ってキャッシュする
  default_cache_behavior {
    target_origin_id           = local.origin_id_frontend
    viewer_protocol_policy     = "https-only"
    allowed_methods            = ["GET", "HEAD"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = data.aws_cloudfront_cache_policy.caching_optimized.id
    response_headers_policy_id = data.aws_cloudfront_response_headers_policy.security_headers.id

    function_association {
      event_type   = "viewer-request"
      function_arn = aws_cloudfront_function.spa_index.arn
    }
  }

  # API。キャッシュせず、リクエストをそのまま ALB に送る。応答は書き換えない
  ordered_cache_behavior {
    path_pattern             = "/api/*"
    target_origin_id         = local.origin_id_api
    viewer_protocol_policy   = "https-only"
    allowed_methods          = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
    cached_methods           = ["GET", "HEAD"]
    cache_policy_id          = data.aws_cloudfront_cache_policy.caching_disabled.id
    origin_request_policy_id = data.aws_cloudfront_origin_request_policy.all_viewer_except_host_header.id
  }

  # WebSocket。API と同じ ALB に送る。CloudFront は WebSocket の Upgrade を設定なしで通す。
  # 接続の確立は GET だけで、WebSocket のヘッダー（Sec-WebSocket-*）、Origin、Cookie はオリジンのリクエストのポリシーで送る
  dynamic "ordered_cache_behavior" {
    for_each = var.websocket_enabled ? ["/ws/*"] : []
    content {
      path_pattern             = ordered_cache_behavior.value
      target_origin_id         = local.origin_id_api
      viewer_protocol_policy   = "https-only"
      allowed_methods          = ["GET", "HEAD"]
      cached_methods           = ["GET", "HEAD"]
      cache_policy_id          = data.aws_cloudfront_cache_policy.caching_disabled.id
      origin_request_policy_id = data.aws_cloudfront_origin_request_policy.all_viewer_except_host_header.id
    }
  }

  # API（ALB）が 502、503、504 を返したとき、S3 のメンテナンスのページを 503 で返す。
  # ECS のタスクが 0 のとき ALB は 503 を返す。ディストリビューションの全体に効くが、S3 は 5xx を返さない。
  # 起動した後に早く戻るよう、エラーの応答は短くだけキャッシュする
  dynamic "custom_error_response" {
    for_each = toset([502, 503, 504])
    content {
      error_code            = custom_error_response.value
      response_code         = 503
      response_page_path    = var.maintenance_page_path
      error_caching_min_ttl = 10
    }
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    acm_certificate_arn      = var.certificate_arn
    ssl_support_method       = "sni-only"
    minimum_protocol_version = "TLSv1.2_2021"
  }

  tags = {
    Name = "rc-${var.env}"
  }
}
