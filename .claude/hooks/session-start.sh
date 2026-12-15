#!/bin/bash
set -euo pipefail

# CLAUDE_CODE_REMOTE はクラウドセッションでだけ "true" になる。ローカルでは依存を入れない
if [ "${CLAUDE_CODE_REMOTE:-}" != "true" ]; then
  exit 0
fi

cd "$CLAUDE_PROJECT_DIR"

if [ -f backend/pyproject.toml ]; then
  (cd backend && uv sync --frozen)
fi

if [ -f frontend/pnpm-lock.yaml ]; then
  corepack enable
  (cd frontend && pnpm install --frozen-lockfile)
fi

# make lint-infra に要る Terraform と tflint を ~/.local/bin に入れる。
# Terraform の版は infra/.terraform-version、tflint の版（mise.toml と同じ）と両方の SHA-256 は
# .github/workflows/ci.yml の infra-lint の値を使う。
# 入れられなくても、ほかの準備は止めずに警告だけ出す
install_infra_tools() {
  local bin_dir="$HOME/.local/bin"
  local tmp
  if [ "$(uname -m)" != "x86_64" ]; then
    echo "session-start: x86_64 ではないので Terraform と tflint を入れません" >&2
    return 0
  fi
  mkdir -p "$bin_dir"
  tmp=$(mktemp -d)

  local tf_version tf_sha
  tf_version=$(tr -d '[:space:]' < infra/.terraform-version)
  tf_sha=$(sed -n 's/^ *TERRAFORM_SHA256: *//p' .github/workflows/ci.yml)
  local installed
  installed=$("$bin_dir/terraform" -version 2>/dev/null || true)
  if ! grep -qx "Terraform v${tf_version}" <<< "$installed"; then
    curl -fsSL --retry 3 -o "$tmp/terraform.zip" \
      "https://releases.hashicorp.com/terraform/${tf_version}/terraform_${tf_version}_linux_amd64.zip" \
      && echo "${tf_sha}  $tmp/terraform.zip" | sha256sum --check --strict --quiet \
      && unzip -oq "$tmp/terraform.zip" terraform -d "$bin_dir" \
      || echo "session-start: Terraform ${tf_version} を入れられませんでした" >&2
  fi

  local tflint_version tflint_sha
  tflint_version=$(sed -n 's/^ *tflint_version: *v//p' .github/workflows/ci.yml)
  tflint_sha=$(sed -n 's/^ *checksums: *//p' .github/workflows/ci.yml)
  installed=$("$bin_dir/tflint" --version 2>/dev/null || true)
  if ! grep -q "^TFLint version ${tflint_version}$" <<< "$installed"; then
    curl -fsSL --retry 3 -o "$tmp/tflint.zip" \
      "https://github.com/terraform-linters/tflint/releases/download/v${tflint_version}/tflint_linux_amd64.zip" \
      && echo "${tflint_sha}  $tmp/tflint.zip" | sha256sum --check --strict --quiet \
      && unzip -oq "$tmp/tflint.zip" tflint -d "$bin_dir" \
      || echo "session-start: tflint ${tflint_version} を入れられませんでした" >&2
  fi

  rm -rf "$tmp"
}

if [ -f infra/.terraform-version ]; then
  install_infra_tools || echo "session-start: Terraform と tflint の準備が途中で失敗しました" >&2
fi
