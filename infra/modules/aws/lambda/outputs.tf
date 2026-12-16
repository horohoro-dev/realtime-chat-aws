# キーは backend/ops/step-functions/ と backend/ops/avatar/ のフォルダの名前
output "function_names" {
  value = local.function_names
}

# 添付の処理のステートマシンが呼ぶ関数（サムネイルと表示用のファイルを作る関数と、結果を API に知らせる関数）の、別名 current の ARN
output "alias_arns_state_machine_functions" {
  value = [for key in local.state_machine_function_keys : local.alias_arns[key]]
}

# API が同期で呼ぶ、プロフィール画像を作る関数の、別名 current の ARN
output "alias_arn_avatar_image" {
  value = local.alias_arns[local.avatar_image_function]
}
