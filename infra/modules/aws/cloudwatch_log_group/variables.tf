variable "env" {
  type = string
}

variable "ecs_retention_in_days" {
  type        = number
  description = "ECS のタスクのログを残す日数"
}

# true のときだけ、添付の動画を圧縮する ECS のタスクのロググループを作る
variable "ecs_compress_video_enabled" {
  type    = bool
  default = false
}

variable "lambda_function_names" {
  type        = list(string)
  description = "ロググループを作る Lambda の関数の名前"
  default     = []
}

variable "lambda_retention_in_days" {
  type        = number
  description = "Lambda の関数のログを残す日数。lambda_function_names を渡すときは必須"
  default     = null

  validation {
    condition     = length(var.lambda_function_names) == 0 || var.lambda_retention_in_days != null
    error_message = "lambda_function_names を渡すときは、lambda_retention_in_days も渡す"
  }
}
