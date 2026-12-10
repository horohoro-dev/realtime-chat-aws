# Step Functions は、標準のワークフローの実行の状態の変化を、既定のイベントバスに出す
resource "aws_cloudwatch_event_rule" "attachments_failed" {
  name        = "rc-attachments-failed-${var.env}"
  description = "Failed, timed out, or aborted executions of the attachment processing state machine"
  event_pattern = jsonencode({
    source        = ["aws.states"]
    "detail-type" = ["Step Functions Execution Status Change"]
    detail = {
      status          = ["FAILED", "TIMED_OUT", "ABORTED"]
      stateMachineArn = [var.attachments_state_machine_arn]
    }
  })
}

resource "aws_cloudwatch_event_target" "attachments_failed" {
  rule = aws_cloudwatch_event_rule.attachments_failed.name
  arn  = var.alerts_topic_arn
}
