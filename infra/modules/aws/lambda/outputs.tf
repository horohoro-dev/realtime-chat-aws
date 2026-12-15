# キーは backend/ops/step-functions/ と backend/ops/avatar/ のフォルダの名前
output "function_names" {
  value = merge(
    { for key, function in aws_lambda_function.processing : key => function.function_name },
    { (local.notify_result_function) = aws_lambda_function.notify_result.function_name },
    { (local.scan_result_function) = aws_lambda_function.scan_result.function_name },
  )
}

# 添付の処理のステートマシンが呼ぶ関数（サムネイルと表示用のファイルを作る関数と、結果を API に知らせる関数）
output "arns_state_machine_functions" {
  value = concat(
    [for key, function in aws_lambda_function.processing : function.arn if key != local.avatar_image_function],
    [aws_lambda_function.notify_result.arn],
  )
}

# API が同期で呼ぶ、プロフィール画像を作る関数
output "arn_avatar_image" {
  value = aws_lambda_function.processing[local.avatar_image_function].arn
}
