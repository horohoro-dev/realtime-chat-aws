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
