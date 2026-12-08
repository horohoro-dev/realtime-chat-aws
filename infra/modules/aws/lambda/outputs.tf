# キーは backend/ops/step-functions/ のフォルダの名前
output "function_names" {
  value = merge(
    { for key, function in aws_lambda_function.processing : key => function.function_name },
    { (local.notify_result_function) = aws_lambda_function.notify_result.function_name },
    { (local.scan_result_function) = aws_lambda_function.scan_result.function_name },
  )
}
