# state は HCP Terraform のワークスペースに置く。plan と apply は、そのワークスペースの VCS 連携で動く。
# ワークスペースの設定（作業フォルダ、ブランチ、AWS の認証の変数）は HCP の画面にある（docs/design/cicd/terraform.md）
terraform {
  cloud {
    organization = "horohoro-dev"

    workspaces {
      project = "realtime-chat"
      name    = "realtime-chat-stg"
    }
  }
}
