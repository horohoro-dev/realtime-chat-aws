/************************************************************
ecspresso が読む値
************************************************************/
# backend/ecspresso/ の定義が {{ ssm `/realtime-chat/<env>/ecspresso/<キー>` }} で読む。
# デプロイするイメージのタグ（/realtime-chat/<env>/<サービス>/image-tag）は、
# デプロイのワークフローと mk/aws.mk が書くので、ここでは作らない
resource "aws_ssm_parameter" "ecspresso" {
  for_each = var.ecspresso

  name  = "/realtime-chat/${var.env}/ecspresso/${each.key}"
  type  = "String"
  value = each.value
}

/************************************************************
フロントエンドのデプロイが読む値
************************************************************/
# .github/workflows/deploy-stg.yml が /realtime-chat/<env>/frontend/<キー> を読む。
# 配置し終えた commit（/realtime-chat/<env>/frontend/deployed-commit）は、
# そのワークフローが書くので、ここでは作らない
resource "aws_ssm_parameter" "frontend" {
  for_each = var.frontend

  name  = "/realtime-chat/${var.env}/frontend/${each.key}"
  type  = "String"
  value = each.value
}

/************************************************************
lambroll が読む値
************************************************************/
# backend/ops/<まとまり>/<関数>/lambroll/<env>/function.json が {{ ssm `/realtime-chat/<env>/lambroll/<キー>` }} で読む。
# function.json はこの値をそのまま埋め込むので、リストは JSON の配列の文字列で渡す
resource "aws_ssm_parameter" "lambroll" {
  for_each = var.lambroll

  name  = "/realtime-chat/${var.env}/lambroll/${each.key}"
  type  = "String"
  value = each.value
}
