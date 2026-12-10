# Lambda のコンテナイメージを手元で動かす入口。mk/aws.mk の後に include する。
#   ROOT_DIR := ../../../../
#   include $(ROOT_DIR)mk/aws.mk
#   include $(ROOT_DIR)mk/lambda.mk
#
# Lambda のベースイメージには Runtime Interface Emulator（RIE）が入っていて、Lambda の外で起動すると、
# 関数を呼ぶ HTTP の入口（8080 番）を開く。
#   1. make build-image ENV=stg
#   2. make run-local ENV=stg（前面で動き続ける。止めるときは Ctrl-C）
#   3. 別の端末で make invoke-local EVENT=event.json
#
# 関数は、AWS_PROFILE のプロファイルの一時的な認証情報で、本物の AWS（S3 など）に触る。
# 関数の環境変数は、Makefile の LAMBDA_ENV_VARS に名前を並べ、手元の環境変数で値を渡す
# （例: ATTACHMENTS_BUCKET=rc-attachments-stg make run-local ENV=stg）。

LAMBDA_LOCAL_PORT ?= 9000
LAMBDA_ENV_VARS ?=
LAMBDA_CONTAINER_NAME ?= rc-$(SERVICE)-local
LAMBDA_INVOKE_URL = http://localhost:$(LAMBDA_LOCAL_PORT)/2015-03-31/functions/function/invocations

run-local: .check-env ## build-image で作ったイメージを、RIE で手元に起動する（例: make run-local ENV=stg）
	eval "$$(aws configure export-credentials --profile $(AWS_PROFILE) --format env)"; \
	docker run --rm --name $(LAMBDA_CONTAINER_NAME) --platform=$(DOCKER_PLATFORM) \
		-p 127.0.0.1:$(LAMBDA_LOCAL_PORT):8080 \
		-e AWS_REGION -e AWS_ACCESS_KEY_ID -e AWS_SECRET_ACCESS_KEY -e AWS_SESSION_TOKEN \
		$(addprefix -e ,$(LAMBDA_ENV_VARS)) \
		$(IMAGE_REPOSITORY_URI):$(IMAGE_TAG)

invoke-local: .check-event ## run-local で起動した関数を、JSON のファイルの入力で呼ぶ（例: make invoke-local EVENT=event.json）
	curl -sS --fail-with-body -X POST $(LAMBDA_INVOKE_URL) --data-binary @$(EVENT)
	@echo

.PHONY: run-local invoke-local

.check-event:
	@test -n "$(EVENT)" || { echo "EVENT に JSON のファイルを指定してください。例: make invoke-local EVENT=event.json" >&2; exit 1; }
	@test -f "$(EVENT)" || { echo "$(EVENT) がありません" >&2; exit 1; }
