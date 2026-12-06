variable "env" {
  type = string
}

variable "rate_limit" {
  type = object({
    # 1つの IP から、evaluation_window_sec 秒のあいだに受けるリクエストの上限。超えた IP は、下回るまで止める
    limit                 = number
    evaluation_window_sec = number
  })
}

variable "log_retention_in_days" {
  type        = number
  description = "WAF のログ（CloudWatch Logs）を残す日数"
}
