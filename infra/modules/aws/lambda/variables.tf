variable "env" {
  type = string
}

variable "ecr_repository_names" {
  type        = map(string)
  description = "関数のイメージを置いた ECR のリポジトリの名前。キーは backend/ops/step-functions/ と backend/ops/avatar/ のフォルダの名前で、compress-image、thumbnail-pdf、compress-video、notify-result、scan-result、avatar-image が要る"
}

variable "bucket_name" {
  type        = string
  description = "添付ファイルを置く S3 のバケットの名前"
}

variable "processing_role_arn" {
  type        = string
  description = "画像と PDF のサムネイルと表示用のファイルを作る関数（compress-image、thumbnail-pdf）の実行ロール"
}

variable "compress_video_role_arn" {
  type        = string
  description = "動画を圧縮し、サムネイルを作る関数（compress-video）の実行ロール"
}

variable "avatar_image_role_arn" {
  type        = string
  description = "プロフィール画像を作る関数（avatar-image）の実行ロール"
}

variable "notify_result" {
  type = object({
    role_arn = string
    # 関数を置くプライベートサブネットと SG
    subnet_ids         = list(string)
    security_group_ids = list(string)
    # POST /api/internal/attachments/results/ の URL
    results_api_url = string
    # ヘッダー X-Internal-Token の値を置いた Secrets Manager のシークレット
    internal_token_secret_arn = string
  })
}

variable "scan_result" {
  type = object({
    role_arn = string
    # 関数を置くプライベートサブネットと SG
    subnet_ids         = list(string)
    security_group_ids = list(string)
    # POST /api/internal/attachments/scan-results/ の URL
    scan_results_api_url = string
    # ヘッダー X-Internal-Token の値を置いた Secrets Manager のシークレット
    internal_token_secret_arn = string
    # 検査の結果のイベントを受けるオブジェクトのキーの接頭辞（例：attachments/）
    object_key_prefixes = list(string)
  })
}
