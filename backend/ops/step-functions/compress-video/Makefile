ROOT_DIR := ../../../../
# このフォルダのテストは pytest-xdist を使わない
PYTEST_ARGS ?=

include $(ROOT_DIR)mk/python.mk
include $(ROOT_DIR)mk/aws.mk
include $(ROOT_DIR)mk/lambda.mk

# make run-local が、手元の環境変数からコンテナに渡す関数の環境変数
LAMBDA_ENV_VARS := ATTACHMENTS_BUCKET

# テストは、OpenH264 のエンコーダーを持つ ffmpeg が要る。make test は FFMPEG_PATH か PATH の ffmpeg を使う。
# make test-image は、イメージの中の ffmpeg でテストを動かすので、手元に ffmpeg が要らない
TEST_IMAGE := rc-$(SERVICE):test
IMAGE := $(IMAGE_REPOSITORY_URI):$(IMAGE_TAG)
INPUT ?=
OUTPUT ?= $(basename $(INPUT))-display.mp4

test-image: ## イメージの中の ffmpeg でテストを動かす（docker build --target test）
	docker build --platform=$(DOCKER_PLATFORM) --provenance=false --target test -t $(TEST_IMAGE) .
	docker run --rm --platform=$(DOCKER_PLATFORM) $(TEST_IMAGE) pytest -p no:cacheprovider $(PYTEST_ARGS)

# イメージは build-image で作ったもの（make build-image ENV=stg）を使う。S3 には触らない。
# Lambda の入口（RIE）を通さずに、イメージの中の python と ffprobe を直接動かす
compress-local: .check-env .check-input ## 手元の動画を、イメージの中で圧縮して結果を表示する（例: make compress-local ENV=stg INPUT=a.mov）
	docker run --rm --platform=$(DOCKER_PLATFORM) --user "$$(id -u):$$(id -g)" \
		-v "$(abspath $(INPUT))":/work/input:ro -v "$(abspath $(dir $(OUTPUT)))":/work/output \
		--entrypoint python $(IMAGE) compress.py /work/input /work/output/$(notdir $(OUTPUT))
	docker run --rm --platform=$(DOCKER_PLATFORM) -v "$(abspath $(dir $(OUTPUT)))":/work/output:ro \
		--entrypoint /opt/ffmpeg/bin/ffprobe $(IMAGE) -v error \
		-show_entries format=duration,size:stream=codec_name,width,height \
		-of compact /work/output/$(notdir $(OUTPUT))

.PHONY: test-image compress-local

.check-input:
	@test -n "$(INPUT)" || { echo "INPUT に動画のファイルを指定してください。例: make compress-local ENV=stg INPUT=a.mov" >&2; exit 1; }
	@test -f "$(INPUT)" || { echo "$(INPUT) がありません" >&2; exit 1; }
