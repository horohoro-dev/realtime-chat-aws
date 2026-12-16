variable "env" {
  type = string
}

# null のときは、GitHub Actions の OIDC プロバイダーとデプロイ用のロールを作らない
variable "github_deploy" {
  type = object({
    repository = string # owner/name
    # GitHub が付ける、オーナーとリポジトリの数字の ID。名前を変えても変わらない
    owner_id      = number
    repository_id = number
    # ロールを引き受けられるジョブ。どちらか一方を渡す。
    # branch：このブランチで動く、environment を付けないジョブ。
    # environment：この GitHub の Environment を付けたジョブ。Environment の保護のルール（承認、ブランチ）が先に効く
    branch      = optional(string)
    environment = optional(string)
    # イメージを push できる ECR のリポジトリ
    ecr_repository_arn = string
    # イメージを push できる、Lambda の関数（添付の処理とプロフィール画像）の ECR のリポジトリ
    lambda_ecr_repository_arns = optional(list(string), [])
    # lambroll で作成と更新ができる Lambda の関数の名前
    lambda_function_names = optional(list(string), [])
    # lambroll が読む値を置いた Parameter Store のパス（/ から始まる）。lambda_function_names を渡すときは渡す
    lambroll_parameter_prefix = optional(string)
    # デプロイで使うイメージのタグを書き込む Parameter Store の名前（/ から始まる）
    image_tag_parameter_name = string
    # デプロイの後に DB への接続を確かめ終えたイメージのタグを書き込む Parameter Store の名前（/ から始まる）
    verified_image_tag_parameter_name = string
    # デプロイの後に DB への接続を確かめ終えたタスク定義の ARN を書き込む Parameter Store の名前（/ から始まる）
    verified_task_definition_parameter_name = string
    # ecspresso が読む値を置いた Parameter Store のパス（/ から始まる）
    ecspresso_parameter_prefix = string
    # 状態を読める RDS の DB インスタンス
    rds_instance_arn = string
    ecs_cluster_arn  = string
    ecs_cluster_name = string
    # 更新、作成できる ECS のサービスの名前
    ecs_service_names = list(string)
    # 1回だけのタスク（run-task）として動かせるタスク定義のファミリー
    ecs_run_task_families = list(string)
    # 1回だけのタスクのログを読むロググループ
    log_group_arns = list(string)
    # 画面のファイルを置く S3 のバケットと、キャッシュを消せる CloudFront のディストリビューション
    frontend_bucket_arn         = string
    cloudfront_distribution_arn = string
    # フロントエンドのデプロイが読む値を置いた Parameter Store のパス（/ から始まる）
    frontend_parameter_prefix = string
  })
  default = null

  validation {
    condition     = var.github_deploy == null || ((var.github_deploy.branch == null) != (var.github_deploy.environment == null))
    error_message = "github_deploy には branch と environment のどちらか一方だけを渡す"
  }

  validation {
    condition     = var.github_deploy == null || var.ecs != null
    error_message = "デプロイ用のロールは ECS のロールを PassRole するので、github_deploy を渡すときは ecs も渡す"
  }
}

# null のときは、GitHub Actions がイメージを読むロールを作らない。
# 別のアカウントの環境にデプロイするジョブが、この環境で確かめたイメージを読むときに渡す
variable "github_image_source" {
  type = object({
    repository    = string # owner/name
    owner_id      = number
    repository_id = number
    # この GitHub の Environment を付けたジョブだけがロールを引き受けられる
    environment = string
    # イメージを取得できる ECR のリポジトリ
    ecr_repository_arn = string
    # DB への接続を確かめ終えたイメージのタグを置いた Parameter Store の名前（/ から始まる）
    verified_image_tag_parameter_name = string
    # イメージを取得できる、Lambda の関数（添付の処理とプロフィール画像）の ECR のリポジトリ
    lambda_ecr_repository_arns = optional(list(string), [])
    # 動かしているイメージを読める Lambda の関数の名前
    lambda_function_names = optional(list(string), [])
  })
  default = null
}

# null のときは、EventBridge Scheduler でリソースを止めて動かすロールを作らない
variable "scheduler" {
  type = object({
    # タスク数を変えられる ECS のサービス
    ecs_service_arns = list(string)
    # 停止と起動ができる RDS の DB インスタンスと EC2 のインスタンス
    rds_instance_arns = list(string)
    ec2_instance_arns = list(string)
  })
  default = null
}

# true のときは、AWS Backup がバックアップと復元に使うロールを作る
variable "backup_enabled" {
  type    = bool
  default = false
}

# null のときは、ECS のタスクの実行ロールとタスクロールを作らない
variable "ecs" {
  type = object({
    # 実行ロールがイメージを取得できる ECR のリポジトリ（API とマイグレーションで共通）
    ecr_repository_arns = list(string)
    # API の実行ロールが読める Secrets Manager のシークレット（タスクの環境変数に入れるもの）と、ログを書けるロググループ
    api_task_secret_arns = list(string)
    api_log_group_arns   = list(string)
    # マイグレーションの実行ロールが読める Secrets Manager のシークレットと、ログを書けるロググループ
    db_migrator_task_secret_arns = list(string)
    db_migrator_log_group_arns   = list(string)
    # API のタスクロールが RDS の IAM 認証で接続できる DB の利用者。
    # resource_id は RDS のインスタンスの ID（db-XXXX）、username は DB の利用者の名前
    api_db_users = list(object({
      resource_id = string
      username    = string
    }))
    # null のときは、API のタスクロールに添付ファイルの権限を付けない
    api_attachments = optional(object({
      # 添付ファイルを置く S3 のバケット
      bucket_arn = string
      # API が実行を始める Step Functions のステートマシン。ステートマシンがまだなくても ARN を渡せる
      state_machine_arn = string
    }))
    # null のときは、API のタスクロールにプロフィール画像の権限を付けない
    api_avatars = optional(object({
      # 画像を置く S3 のバケット
      bucket_arn = string
      # API が同期で呼ぶ、プロフィール画像を作る Lambda の関数の、別名を付けた ARN（AVATAR_FUNCTION_NAME で呼ぶもの）
      function_arn = string
    }))
  })
  default = null
}

# null のときは、GuardDuty の S3 のマルウェア検査が使うロールを作らない
variable "malware_protection" {
  type = object({
    # 検査するバケット
    bucket_arn = string
    # 検査するオブジェクトのキーの接頭辞（例：attachments/）。保護の計画の object_prefixes と同じ値を渡す
    object_prefixes = list(string)
  })
  default = null
}

# null のときは、Step Functions から呼ぶ添付の処理の Lambda の実行ロールを作らない
variable "attachments_lambda" {
  type = object({
    # 添付ファイルを置く S3 のバケット
    bucket_arn = string
    # サムネイルと表示用のファイルを作る関数がログを書くロググループ
    processing_log_group_arns = list(string)
    # 処理の結果と検査の結果を知らせる関数が読む、API の内部向けの入口のトークンの Secrets Manager のシークレット
    internal_token_secret_arn = string
  })
  default = null
}

# null のときは、添付の処理のステートマシンの実行ロールを作らない
variable "attachments_state_machine" {
  type = object({
    # 添付ファイルを置く S3 のバケット。ステートマシンは attachments/ を読んで消し、PDF の写しを display/ に置く
    bucket_arn = string
    # ステートマシンが呼ぶ Lambda の関数の、別名を付けた ARN（定義が呼ぶ ARN と同じもの）
    lambda_function_arns = list(string)
  })
  default = null
}

# null のときは、添付の動画を圧縮し、サムネイルを作る Lambda の実行ロールを作らない
variable "compress_video" {
  type = object({
    # 添付ファイルを置く S3 のバケット。関数は attachments/ を読み、thumbnails/ と display/ に書く
    bucket_arn = string
    # 関数がログを書くロググループ
    log_group_arn = string
  })
  default = null
}

# null のときは、プロフィール画像を作る Lambda の実行ロールを作らない
variable "avatar_image" {
  type = object({
    # 画像を置く S3 のバケット。関数は avatar-uploads/ を読んで消し、avatars/ に書く
    bucket_arn = string
    # 関数がログを書くロググループ
    log_group_arn = string
  })
  default = null
}

# false のときは、Amazon Q Developer in chat applications が Slack に通知を送るときのロールを作らない
variable "chatbot_enabled" {
  type    = bool
  default = false
}
