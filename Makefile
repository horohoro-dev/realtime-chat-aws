# リポジトリ全体の入口。中身は各サービスの Makefile（backend/、frontend/、backend/ops/step-functions/*/、backend/ops/avatar/*/）に任せる。
# 各サービスの Makefile は mk/ の .mk を include し、同じ名前の入口（setup、lint、fix、test）を持つ。
# CI（.github/workflows/ci.yml）と同じコマンドを手元で動かす。

ROOT_DIR := ./
include $(ROOT_DIR)mk/common.mk

SERVICES := backend frontend step-functions avatar
# Step Functions から呼ぶ Lambda の関数。フォルダごとに依存と Makefile を持つ
STEP_FUNCTIONS := $(patsubst %/Makefile,%,$(wildcard backend/ops/step-functions/*/Makefile))
# API が同期で呼ぶ、プロフィール画像の Lambda の関数。フォルダごとに依存と Makefile を持つ
AVATAR := $(patsubst %/Makefile,%,$(wildcard backend/ops/avatar/*/Makefile))

setup: $(addprefix setup-,$(SERVICES)) ## すべての依存を入れる
check: lint test ## lint とテストをすべて動かす
fix: $(addprefix fix-,$(SERVICES)) ## 整形と、安全な自動修正をすべて行う。残った違反は make lint で見る
lint: $(addprefix lint-,$(SERVICES)) lint-infra ## すべての lint と型検査を動かす
test: $(addprefix test-,$(SERVICES)) ## すべてのテストを動かす

setup-backend: ## バックエンドの依存を入れる（uv）
	$(MAKE) -C backend setup
setup-frontend: ## フロントエンドの依存を入れる（pnpm）
	$(MAKE) -C frontend setup
fix-backend: ## バックエンドの整形と自動修正（ruff）
	$(MAKE) -C backend fix
fix-frontend: ## フロントエンドの整形と自動修正（biome）
	$(MAKE) -C frontend fix
lint-backend: ## バックエンドの lint（ruff）
	$(MAKE) -C backend lint
lint-frontend: ## フロントエンドの lint と型検査（biome、tsc）
	$(MAKE) -C frontend lint
test-backend: ## バックエンドのテスト（pytest）
	$(MAKE) -C backend test
test-frontend: ## フロントエンドのテスト（vitest）
	$(MAKE) -C frontend test
setup-step-functions: ## backend/ops/step-functions/ のフォルダごとの依存を入れる（uv）
	for d in $(STEP_FUNCTIONS); do $(MAKE) -C $$d setup || exit 1; done
fix-step-functions: ## backend/ops/step-functions/ の整形と自動修正（ruff）
	for d in $(STEP_FUNCTIONS); do $(MAKE) -C $$d fix || exit 1; done
lint-step-functions: ## backend/ops/step-functions/ のフォルダごとの lint（ruff）
	for d in $(STEP_FUNCTIONS); do $(MAKE) -C $$d lint || exit 1; done
test-step-functions: ## backend/ops/step-functions/ のフォルダごとのテスト（pytest）。compress-video の動画のテストは OpenH264 を持つ ffmpeg（FFMPEG_PATH）が要り、なければ飛ばす
	for d in $(STEP_FUNCTIONS); do $(MAKE) -C $$d test || exit 1; done
setup-avatar: ## backend/ops/avatar/ のフォルダごとの依存を入れる（uv）
	for d in $(AVATAR); do $(MAKE) -C $$d setup || exit 1; done
fix-avatar: ## backend/ops/avatar/ の整形と自動修正（ruff）
	for d in $(AVATAR); do $(MAKE) -C $$d fix || exit 1; done
lint-avatar: ## backend/ops/avatar/ のフォルダごとの lint（ruff）
	for d in $(AVATAR); do $(MAKE) -C $$d lint || exit 1; done
test-avatar: ## backend/ops/avatar/ のフォルダごとのテスト（pytest）
	for d in $(AVATAR); do $(MAKE) -C $$d test || exit 1; done

# tflint は環境のルートを既定のルールで、モジュールを infra/modules/.tflint.hcl のルールで検査する。
# --recursive は各フォルダの .tflint.hcl を読まないので、モジュールの設定は --config に絶対パスで渡す
# 環境のルートは、infra の直下のフォルダのうち modules 以外
TF_ROOTS := $(filter-out infra/modules,$(patsubst %/,%,$(wildcard infra/*/)))

lint-infra: ## インフラの検査（terraform fmt、tflint）。AWS には接続しない
	@if [ -d infra ]; then \
		terraform fmt -check -diff -recursive infra \
		&& for d in $(TF_ROOTS); do tflint --chdir=$$d || exit 1; done \
		&& tflint --chdir=infra/modules --recursive --config=$(CURDIR)/infra/modules/.tflint.hcl; \
	else echo "infra/ がないので lint-infra を飛ばします"; fi

e2e: ## E2E テスト（Playwright）。DB は E2E_DATABASE_URL（既定は localhost:5432 の e2e）
	$(MAKE) -C frontend e2e

api: ## API 定義（api/openapi.yaml）を出力し、フロントエンドの型を作り直す
	$(MAKE) -C backend schema
	$(MAKE) -C frontend gen-api

db-up: ## 手元の PostgreSQL と Valkey を起動する
	$(MAKE) -C backend db-up

aws-up: .check-env ## RDS、NAT インスタンス、API のタスクを起動する（例: make aws-up ENV=stg）
	MODE=up ENV=$(ENV) ./scripts/aws_cost_cutter/main.sh

aws-down: .check-env ## API のタスク、RDS、NAT インスタンスを止める（例: make aws-down ENV=stg）
	MODE=down ENV=$(ENV) ./scripts/aws_cost_cutter/main.sh

labels: ## issue ループのラベルを GitHub に作る。人が gh にログインして1回だけ動かす
	gh label create loop:ready --force --color 0e8a16 --description "ループが着手してよい issue"
	gh label create loop:in-progress --force --color fbca04 --description "ループが作業中、または PR がマージ待ちの issue"
	gh label create loop:needs-human --force --color d93f0b --description "ループでは進められず、人の判断が要る"
	gh label create loop:awaiting-merge --force --color 1d76db --description "レビュー対応が済み、人のマージを待つ PR"
	gh label create awaiting-main --force --color 0E8A16 --description "作業は済み、develop にマージ済み。main へのマージ待ち"

.PHONY: setup check fix lint test lint-infra e2e api db-up aws-up aws-down labels \
	setup-backend setup-frontend fix-backend fix-frontend \
	lint-backend lint-frontend test-backend test-frontend \
	setup-step-functions fix-step-functions lint-step-functions test-step-functions \
	setup-avatar fix-avatar lint-avatar test-avatar
