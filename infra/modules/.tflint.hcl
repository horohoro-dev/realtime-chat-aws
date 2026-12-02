# モジュールの tflint の設定。Terraform とプロバイダーの版は、環境のルート（infra/stg、infra/prd）の versions.tf で決める
plugin "terraform" {
  enabled = true
  preset  = "recommended"
}

rule "terraform_required_version" {
  enabled = false
}

rule "terraform_required_providers" {
  enabled = false
}
