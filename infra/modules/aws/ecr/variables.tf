variable "env" {
  type = string
}

variable "keep_image_count" {
  type        = number
  description = "リポジトリごとに、すべてのイメージ（デプロイしたイメージを含む）を新しいほうから数えて残す数。デプロイしたイメージは、この数を超えても keep_deployed_image_count の数までは消えない"
}

variable "keep_deployed_image_count" {
  type        = number
  description = "リポジトリごとに、デプロイしたイメージ（deployed- のタグ）を新しいほうから残す数"
}

variable "step_functions" {
  type        = list(string)
  description = "Step Functions から呼ぶ関数とタスクのイメージのリポジトリを作る、backend/ops/step-functions/ のフォルダの名前"
  default     = []
}

variable "avatar" {
  type        = list(string)
  description = "プロフィール画像の関数のイメージのリポジトリを作る、backend/ops/avatar/ のフォルダの名前"
  default     = []
}
