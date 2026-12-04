variable "env" {
  type = string
}

# 信頼ポリシーで許す HCP Terraform の組織、プロジェクト、ワークスペースの名前。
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
