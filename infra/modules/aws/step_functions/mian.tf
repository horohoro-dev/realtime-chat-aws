resource "aws_sfn_state_machine" "attachements" {
  definition = jsonencode({
    Comment       = "添付を1つ、GuardDuty の検査の結果（入力の scan_status）と種類に合わせて処理し、結果を API に知らせる"
    QueryLanguage = "JSONata"
    StartAt       = "StoreValues"
    States = {
      CheckForFailures = {
        Choices = [{
          Condition = "{% $states.input.status != 'ready' or $states.input.display_status = 'failed' %}"
          Next      = "FailExecution"
        }]
        Comment = "添付を処理できなかったかを調べる"
        Default = "Done"
        Type    = "Choice"
      }
      ChooseByKind = {
        Choices = [{
          Condition = "{% $attachment.kind = 'image' %}"
          Next      = "ProcessImage"
          }, {
          Condition = "{% $attachment.kind = 'video' %}"
          Next      = "CompressVideo"
          }, {
          Condition = "{% $attachment.kind = 'pdf' %}"
          Next      = "CreatePdfThumbnail"
        }]
        Comment = "添付の種類で、処理する Lambda を選ぶ"
        Default = "MarkFailed"
        Type    = "Choice"
      }
      ChooseByScanResult = {
        Choices = [{
          Condition = "{% $states.input.scan_status = 'NO_THREATS_FOUND' %}"
          Next      = "ChooseByKind"
          }, {
          Condition = "{% $states.input.scan_status = 'THREATS_FOUND' %}"
          Next      = "DeleteInfectedOriginal"
        }]
        Comment = "GuardDuty の検査の結果（入力の scan_status）で、脅威がなければ処理へ、脅威があれば元のファイルを消す。検査できなかったものは失敗とする"
        Default = "MarkFailed"
        Type    = "Choice"
      }
      CleanUpOriginal = {
        Arguments = {
          Bucket = "rc-attachments-${var.env}"
          Key    = "{% $attachment.key %}"
        }
        Catch = [{
          Comment     = "消せなくても結果は変えない。残ったファイルは1日のライフサイクルで消える"
          ErrorEquals = ["States.ALL"]
          Next        = "NotifyResult"
          Output      = "{% $states.input %}"
        }]
        Comment  = "処理の終わった元のファイルを消す。消せなくても結果は変えない（attachments/ は1日のライフサイクルで消える）"
        Next     = "NotifyResult"
        Output   = "{% $states.input %}"
        Resource = "arn:aws:states:::aws-sdk:s3:deleteObject"
        Type     = "Task"
      }
      CompressVideo = {
        Arguments = {
          FunctionName = "arn:aws:lambda:ap-northeast-1:${var.aws_account_id}:function:rc-compress-video-${var.env}:$LATEST"
          Payload      = "{% $attachment %}"
        }
        Catch = [{
          Comment     = "処理できなかったので、この添付を失敗とする"
          ErrorEquals = ["States.ALL"]
          Next        = "MarkFailed"
        }]
        Comment  = "表示用の動画（MP4）とサムネイルを作る。1回の上限は Lambda の上限の15分"
        Next     = "CleanUpOriginal"
        Output   = "{% $states.result.Payload %}"
        Resource = "arn:aws:states:::lambda:invoke"
        Retry = [{
          BackoffRate     = 2
          Comment         = "ファイルの中身が読めないので、やり直さない"
          ErrorEquals     = ["UnreadableFileError"]
          IntervalSeconds = 1
          MaxAttempts     = 0
          }, {
          BackoffRate     = 2
          Comment         = "一時的な失敗に備えて、2秒と4秒の間をあけて2回までやり直す"
          ErrorEquals     = ["States.ALL"]
          IntervalSeconds = 2
          MaxAttempts     = 2
        }]
        TimeoutSeconds = 900
        Type           = "Task"
      }
      CopyPdf = {
        Arguments = {
          Bucket           = "rc-attachments-${var.env}"
          CopySource       = "{% 'rc-attachments-${var.env}/' & $attachment.key %}"
          Key              = "{% 'display/' & $substringAfter($attachment.key, 'attachments/') & '.pdf' %}"
          TaggingDirective = "REPLACE"
        }
        Catch = [{
          Comment     = "処理できなかったので、この添付を失敗とする"
          ErrorEquals = ["States.ALL"]
          Next        = "MarkFailed"
        }]
        Comment = "元の PDF を display/ に写す。利用者に渡すのはこの写し。検査の結果のタグは写さない"
        Next    = "CleanUpOriginal"
        Output = {
          display_status = "ready"
          id             = "{% $attachment.id %}"
          status         = "ready"
        }
        Resource = "arn:aws:states:::aws-sdk:s3:copyObject"
        Type     = "Task"
      }
      CreatePdfThumbnail = {
        Arguments = {
          FunctionName = "arn:aws:lambda:ap-northeast-1:${var.aws_account_id}:function:rc-thumbnail-pdf-${var.env}:$LATEST"
          Payload      = "{% $attachment %}"
        }
        Catch = [{
          Comment     = "処理できなかったので、この添付を失敗とする"
          ErrorEquals = ["States.ALL"]
          Next        = "MarkFailed"
        }]
        Comment  = "PDF のサムネイルを作る。利用者に渡す写しは CopyPdf で作る"
        Next     = "CopyPdf"
        Output   = "{% $states.result.Payload %}"
        Resource = "arn:aws:states:::lambda:invoke"
        Retry = [{
          BackoffRate     = 2
          Comment         = "ファイルの中身が読めないので、やり直さない"
          ErrorEquals     = ["UnreadableFileError"]
          IntervalSeconds = 1
          MaxAttempts     = 0
          }, {
          BackoffRate     = 2
          Comment         = "一時的な失敗に備えて、2秒と4秒の間をあけて2回までやり直す"
          ErrorEquals     = ["States.ALL"]
          IntervalSeconds = 2
          MaxAttempts     = 2
        }]
        Type = "Task"
      }
      DeleteInfectedOriginal = {
        Arguments = {
          Bucket = "rc-attachments-${var.env}"
          Key    = "{% $attachment.key %}"
        }
        Catch = [{
          Comment     = "消せなくても感染の結果は変えない。残ったファイルは1日のライフサイクルで消える"
          ErrorEquals = ["States.ALL"]
          Next        = "MarkInfected"
        }]
        Comment  = "GuardDuty の検査の結果で脅威が見つかった元のファイルを消す"
        Next     = "MarkInfected"
        Resource = "arn:aws:states:::aws-sdk:s3:deleteObject"
        Type     = "Task"
      }
      Done = {
        Comment = "添付を処理できた"
        Type    = "Succeed"
      }
      FailExecution = {
        Comment = "添付を処理できなかったことを、実行の失敗として残す。結果は API に知らせてある"
        Error   = "AttachmentFailed"
        Type    = "Fail"
      }
      MarkFailed = {
        Comment = "処理できなかったことを、API に知らせる結果（status を failed）として作る"
        Next    = "CleanUpOriginal"
        Output = {
          id     = "{% $attachment.id %}"
          status = "failed"
        }
        Type = "Pass"
      }
      MarkInfected = {
        Comment = "マルウェアが見つかったことを、API に知らせる結果（status を infected）として作る"
        Next    = "NotifyResult"
        Output = {
          id     = "{% $attachment.id %}"
          status = "infected"
        }
        Type = "Pass"
      }
      NotifyResult = {
        Arguments = {
          FunctionName = "arn:aws:lambda:ap-northeast-1:${var.aws_account_id}:function:rc-notify-result-${var.env}:$LATEST"
          Payload = {
            message_id = "{% $messageId %}"
            results    = ["{% $states.input %}"]
          }
        }
        Comment  = "添付ファイルの処理結果を API に知らせる。知らせられなければ実行を失敗にする"
        Next     = "CheckForFailures"
        Output   = "{% $states.input %}"
        Resource = "arn:aws:states:::lambda:invoke"
        Retry = [{
          BackoffRate     = 2
          Comment         = "API が結果を受け付けないので、やり直さない"
          ErrorEquals     = ["ResultRejectedError", "InvalidResultError"]
          IntervalSeconds = 1
          MaxAttempts     = 0
          }, {
          BackoffRate     = 2
          Comment         = "API が応えないときに備えて、5秒、10秒、20秒、40秒の間をあけて4回までやり直す"
          ErrorEquals     = ["States.ALL"]
          IntervalSeconds = 5
          MaxAttempts     = 4
        }]
        Type = "Task"
      }
      ProcessImage = {
        Arguments = {
          FunctionName = "arn:aws:lambda:ap-northeast-1:${var.aws_account_id}:function:rc-compress-image-${var.env}:$LATEST"
          Payload      = "{% $attachment %}"
        }
        Catch = [{
          Comment     = "処理できなかったので、この添付を失敗とする"
          ErrorEquals = ["States.ALL"]
          Next        = "MarkFailed"
        }]
        Comment  = "表示用の画像（WebP、位置情報なし）とサムネイルを作る"
        Next     = "CleanUpOriginal"
        Output   = "{% $states.result.Payload %}"
        Resource = "arn:aws:states:::lambda:invoke"
        Retry = [{
          BackoffRate     = 2
          Comment         = "ファイルの中身が読めないので、やり直さない"
          ErrorEquals     = ["UnreadableFileError"]
          IntervalSeconds = 1
          MaxAttempts     = 0
          }, {
          BackoffRate     = 2
          Comment         = "一時的な失敗に備えて、2秒と4秒の間をあけて2回までやり直す"
          ErrorEquals     = ["States.ALL"]
          IntervalSeconds = 2
          MaxAttempts     = 2
        }]
        Type = "Task"
      }
      StoreValues = {
        Assign = {
          attachment = "{% $states.input.attachment %}"
          messageId  = "{% $states.input.message_id %}"
        }
        Comment = "後のステートで使うメッセージの id と添付を変数に入れる"
        Next    = "ChooseByScanResult"
        Type    = "Pass"
      }
    }
  })
  name     = "rc-attachments-${var.env}"
  publish  = false
  region   = "ap-northeast-1"
  role_arn = "arn:aws:iam::${var.aws_account_id}:role/service-role/StepFunctions-rc-attachments-${var.env}-role-0ooiqrvzu"
  tags     = {}
  tags_all = {}
  type     = "STANDARD"
  encryption_configuration {
    type = "AWS_OWNED_KEY"
  }
  logging_configuration {
    include_execution_data = false
    level                  = "OFF"
    log_destination        = null
  }
  tracing_configuration {
    enabled = false
  }
}
