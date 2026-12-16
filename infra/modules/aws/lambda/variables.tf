variable "env" {
  type = string
}

variable "ecr_repository_names" {
  type        = map(string)
  description = "関数のイメージを置いた ECR のリポジトリの名前。キーは backend/ops/step-functions/ と backend/ops/avatar/ のフォルダの名前で、compress-image、thumbnail-pdf、compress-video、notify-result、scan-result、avatar-image が要る"
}

variable "bucket_name" {
  type        = string
  description = "添付ファイルとプロフィール画像の元のファイルを置く S3 のバケットの名前"
}

variable "scan_result_object_key_prefixes" {
  type        = list(string)
  description = "GuardDuty の検査の結果のイベントを scan-result の関数に届けるオブジェクトのキーの接頭辞（例：attachments/）"
}
