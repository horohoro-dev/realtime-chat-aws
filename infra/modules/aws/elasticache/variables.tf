variable "env" {
  type = string
}

variable "subnet_ids" {
  type        = list(string)
  description = "キャッシュを置くプライベートサブネット。2つ以上の AZ のものが要る"
}

variable "security_group_ids" {
  type = list(string)
}

variable "max_data_storage_gb" {
  type        = number
  description = "データの量の上限（GB）。超えると、期限のないデータの書き込みが OOM のエラーで拒まれる"
}

variable "max_ecpu_per_second" {
  type        = number
  description = "1秒あたりの処理（ECPU）の上限。超えると、命令が絞られる（スロットリング）"
}
