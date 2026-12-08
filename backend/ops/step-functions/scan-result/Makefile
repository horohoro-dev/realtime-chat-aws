ROOT_DIR := ../../../../
# このフォルダのテストは pytest-xdist を使わない
PYTEST_ARGS ?=

include $(ROOT_DIR)mk/python.mk
include $(ROOT_DIR)mk/aws.mk
include $(ROOT_DIR)mk/lambda.mk

# make run-local が、手元の環境変数からコンテナに渡す関数の環境変数
LAMBDA_ENV_VARS := SCAN_RESULTS_API_URL INTERNAL_TOKEN_SECRET_ID
