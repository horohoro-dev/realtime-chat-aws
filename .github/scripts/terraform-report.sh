#!/usr/bin/env bash
# Terraform の plan か apply の結果を Markdown にまとめ、Job Summary、ジョブの標準出力、PR のコメントに出す。
# 使い方: terraform-report.sh plan|apply（infra/<環境> で動かす）
#
# 出すのは、件数の行、変わるリソースの操作とアドレス、S3 のログの場所と、ログを見るコマンドだけ。
# 公開リポジトリなので、plan の値や terraform のほかの出力は出さない（docs/design/cicd/terraform.md の5章）。
#
# 読む環境変数:
#   TF_ENV、CI_BUCKET、RUN_KEY: terraform.yml の env
#   GH_TOKEN: PR にコメントするトークン（pull-requests: write）
#   EVENT_NAME、PR_NUMBER: pull_request のときは PR の番号。push のときは、その commit が入った PR を探す
#   COMMIT_SHA: 報告に書く commit。pull_request の GITHUB_SHA は PR をマージした仮の commit なので、PR の head を渡す
#   GITHUB_REPOSITORY、GITHUB_SERVER_URL、GITHUB_RUN_ID、GITHUB_STEP_SUMMARY、GITHUB_WORKSPACE: Actions が渡す
set -uo pipefail

kind="$1"
log_file="${kind}.log"
log_uri="s3://${CI_BUCKET}/logs/${TF_ENV}/${RUN_KEY}/${log_file}"
run_url="${GITHUB_SERVER_URL}/${GITHUB_REPOSITORY}/actions/runs/${GITHUB_RUN_ID}"
marker="<!-- terraform-report:${TF_ENV}:${kind}:${EVENT_NAME} -->"

if [ "$kind" = "plan" ]; then
  result_pattern='^(Plan: |No changes\.)'
else
  result_pattern='^Apply complete!'
fi

result=""
if [ -f "$log_file" ]; then
  result=$(grep -E "$result_pattern" "$log_file" || true)
fi
if [ -z "$result" ]; then
  result="${kind} の結果の行がありません。失敗したか、途中で止まりました。下のログを見てください"
fi

# show と jq のエラーの文には plan の値が入りうるので、ログに出さない
rows=""
table_error=""
if [ "$kind" = "plan" ]; then
  if [ -f tfplan ] \
    && terraform show -json tfplan > plan.json 2> /dev/null \
    && rows=$(jq -r -f "${GITHUB_WORKSPACE}/.github/scripts/terraform-plan-summary.jq" plan.json 2> /dev/null); then
    :
  else
    rows=""
    table_error="変わるリソースの一覧を作れませんでした。下のログを見てください"
  fi
fi

report=$(mktemp)
{
  echo "$marker"
  echo "## ${TF_ENV} の ${kind}"
  echo
  echo '```'
  echo "$result"
  echo '```'
  echo
  if [ -n "$rows" ]; then
    echo "| 操作 | リソース | 移動元 |"
    echo "|---|---|---|"
    echo "$rows"
    echo
  elif [ -n "$table_error" ]; then
    echo "$table_error"
    echo
  fi
  echo "### ログ"
  echo
  echo "- 場所: \`${log_uri}\`"
  echo "- ${TF_ENV} のアカウントの認証情報（\`AWS_PROFILE\` など）で、次を実行すると読めます"
  echo
  echo '```bash'
  echo "aws s3 cp ${log_uri} -"
  echo '```'
  echo
  echo "commit \`${COMMIT_SHA:0:7}\`、[実行](${run_url})"
} > "$report"

cat "$report" >> "$GITHUB_STEP_SUMMARY"

echo "----- ${TF_ENV} の ${kind} の結果 -----"
cat "$report"
echo "----- ここまで -----"

pr="${PR_NUMBER:-}"
if [ "$EVENT_NAME" = "push" ]; then
  pr=$(gh api "repos/${GITHUB_REPOSITORY}/commits/${COMMIT_SHA}/pulls" \
    --jq '[.[] | select(.merged_at != null)][0].number // empty' 2> /dev/null || true)
fi
if [ -z "$pr" ]; then
  echo "コメントする PR が見つからないので、PR にはコメントしません"
  exit 0
fi

# 同じ PR、環境、種類、きっかけのコメントがあれば、新しく足さずに更新する
comment_id=""
for page in 1 2 3 4 5 6 7 8 9 10; do
  comments=$(gh api "repos/${GITHUB_REPOSITORY}/issues/${pr}/comments?per_page=100&page=${page}" 2> /dev/null) || break
  comment_id=$(jq -r --arg marker "$marker" \
    '[.[] | select(.user.login == "github-actions[bot]" and (.body | startswith($marker)))][0].id // empty' \
    <<< "$comments")
  if [ -n "$comment_id" ] || [ "$(jq 'length' <<< "$comments")" -lt 100 ]; then
    break
  fi
done

if [ -n "$comment_id" ]; then
  gh api -X PATCH "repos/${GITHUB_REPOSITORY}/issues/comments/${comment_id}" -F "body=@${report}" > /dev/null \
    && echo "PR #${pr} のコメントを更新しました" \
    || echo "::warning::PR #${pr} のコメントを更新できませんでした"
else
  gh api -X POST "repos/${GITHUB_REPOSITORY}/issues/${pr}/comments" -F "body=@${report}" > /dev/null \
    && echo "PR #${pr} にコメントしました" \
    || echo "::warning::PR #${pr} にコメントできませんでした"
fi
