# CloudFront に付ける Web ACL は、us-east-1 に作る
locals {
  region = "us-east-1"
  name   = "rc-${var.env}"

  # ログとリクエストのサンプルで値を伏せるヘッダー。名前は小文字で書く
  secret_headers = ["cookie", "x-csrftoken"]

  # AWS のマネージドルールグループ。どれもプレミアムでないので、2027-02-01 からの WAF の料金では基本の料金に含まれる。
  # ルールの中の対象を除外するときは、rule_action_overrides に名前と理由を書く
  managed_rule_groups = {
    ip-reputation = {
      priority              = 0
      name                  = "AWSManagedRulesAmazonIpReputationList"
      rule_action_overrides = {}
    }
    common = {
      priority              = 2
      name                  = "AWSManagedRulesCommonRuleSet"
      rule_action_overrides = {}
    }
    known-bad-inputs = {
      priority              = 3
      name                  = "AWSManagedRulesKnownBadInputsRuleSet"
      rule_action_overrides = {}
    }
    sqli = {
      priority = 4
      name     = "AWSManagedRulesSQLiRuleSet"
      # チャットの本文に SQL の文が入ると当たることがあるので、すべてのルールを数えるだけにする。止める前に stg の WAF のログで誤検知を確かめる（ADR-0006）
      rule_action_overrides = {
        for rule in [
          "SQLi_QUERYARGUMENTS",
          "SQLiExtendedPatterns_QUERYARGUMENTS",
          "SQLi_BODY",
          "SQLiExtendedPatterns_BODY",
          "SQLiExtendedPatterns_HEADER",
          "SQLi_COOKIE",
          "SQLi_URIPATH",
          "SQLiExtendedPatterns_URIPATH",
        ] : rule => "誤検知を確かめるまで止めない"
      }
    }
  }
}

resource "aws_wafv2_web_acl" "main" {
  region      = local.region
  name        = local.name
  description = "Protects the CloudFront distribution of ${var.env}"
  scope       = "CLOUDFRONT"

  default_action {
    allow {}
  }

  # Cookie にはセッションと CSRF のトークンが入り、画面は書き込みのときに CSRF のトークンを X-CSRFToken ヘッダーでも送る。
  # ログの redacted_fields はリクエストのサンプルには効かないので、データ保護で、ログとサンプルの両方の値を置き換える
  data_protection_config {
    dynamic "data_protection" {
      for_each = local.secret_headers
      content {
        action = "SUBSTITUTION"

        field {
          field_type = "SINGLE_HEADER"
          field_keys = [data_protection.value]
        }
      }
    }
  }

  dynamic "rule" {
    for_each = local.managed_rule_groups
    content {
      name     = rule.key
      priority = rule.value.priority

      override_action {
        none {}
      }

      statement {
        managed_rule_group_statement {
          vendor_name = "AWS"
          name        = rule.value.name

          dynamic "rule_action_override" {
            for_each = rule.value.rule_action_overrides
            content {
              name = rule_action_override.key
              action_to_use {
                count {}
              }
            }
          }
        }
      }

      visibility_config {
        cloudwatch_metrics_enabled = true
        metric_name                = "${local.name}-${rule.key}"
        sampled_requests_enabled   = true
      }
    }
  }

  # CloudFront を通るので、送信元の IP は利用者の IP になる
  rule {
    name     = "rate-limit"
    priority = 1

    action {
      block {}
    }

    statement {
      rate_based_statement {
        limit                 = var.rate_limit.limit
        evaluation_window_sec = var.rate_limit.evaluation_window_sec
        aggregate_key_type    = "IP"
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "${local.name}-rate-limit"
      sampled_requests_enabled   = true
    }
  }

  # パスを URL デコードし、// や /./ を詰めてから接頭辞と比べる。%2F や // を混ぜたパスも止める
  dynamic "rule" {
    for_each = var.blocked_path_prefixes
    content {
      name     = "blocked-path-${rule.key}"
      priority = 10 + rule.key

      action {
        block {}
      }

      statement {
        byte_match_statement {
          search_string         = rule.value
          positional_constraint = "STARTS_WITH"

          field_to_match {
            uri_path {}
          }

          text_transformation {
            priority = 0
            type     = "URL_DECODE"
          }

          text_transformation {
            priority = 1
            type     = "NORMALIZE_PATH"
          }
        }
      }

      visibility_config {
        cloudwatch_metrics_enabled = true
        metric_name                = "${local.name}-blocked-path-${rule.key}"
        sampled_requests_enabled   = true
      }
    }
  }

  visibility_config {
    cloudwatch_metrics_enabled = true
    metric_name                = local.name
    sampled_requests_enabled   = true
  }

  tags = {
    Name = local.name
  }
}

/************************************************************
ログ
************************************************************/
# WAF のログを送るロググループの名前は、aws-waf-logs- で始める決まり
resource "aws_cloudwatch_log_group" "waf" {
  region            = local.region
  name              = "aws-waf-logs-${local.name}"
  retention_in_days = var.log_retention_in_days
}

# local.secret_headers の値はログに残さない
resource "aws_wafv2_web_acl_logging_configuration" "main" {
  region                  = local.region
  resource_arn            = aws_wafv2_web_acl.main.arn
  log_destination_configs = [aws_cloudwatch_log_group.waf.arn]

  dynamic "redacted_fields" {
    for_each = local.secret_headers
    content {
      single_header {
        name = redacted_fields.value
      }
    }
  }

  # 誤検知を調べるために、止めたリクエストと、除外して数えただけのリクエストを残す。通したリクエストは残さない
  logging_filter {
    default_behavior = "DROP"

    filter {
      behavior    = "KEEP"
      requirement = "MEETS_ANY"

      condition {
        action_condition {
          action = "BLOCK"
        }
      }

      condition {
        action_condition {
          action = "COUNT"
        }
      }

      condition {
        action_condition {
          action = "EXCLUDED_AS_COUNT"
        }
      }
    }
  }
}
