variable "env" {
  type = string
}

# HCP Terraform のロールを引き受けられる組織、プロジェクト、ワークスペースの名前。
# HCP 側で名前を変えると、ロールを引き受けられなくなる
variable "hcp_organization" {
  type = string
}

variable "hcp_project" {
  type = string
}

variable "hcp_workspace" {
  type = string
}

# null のときは、GitHub Actions の OIDC プロバイダーとデプロイ用のロールを作らない
variable "github_deploy" {
  type = object({
    repository = string # owner/name
    branch     = string # このブランチへの push のジョブだけがロールを引き受けられる
    # イメージを push できる ECR のリポジトリ
    ecr_repository_arn = string
    # デプロイで使うイメージのタグを書き込む Parameter Store の名前（/ から始まる）
    image_tag_parameter_name = string
    # ecspresso が読む値を置いた Parameter Store のパス（/ から始まる）
    ecspresso_parameter_prefix = string
    ecs_cluster_arn            = string
    ecs_cluster_name           = string
    # 更新、作成できる ECS のサービスの名前
    ecs_service_names = list(string)
    # 1回だけのタスク（run-task）として動かせるタスク定義のファミリー
    ecs_run_task_families = list(string)
    # タスク定義に渡せる、タスクの実行ロールとタスクロール
    pass_role_arns = list(string)
    # 1回だけのタスクのログを読むロググループ
    log_group_arns = list(string)
  })
  default = null
}
