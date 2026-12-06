# shellcheck shell=bash

is_installed() {
  command -v "$1" &>/dev/null
}

force_enabled() {
  [[ "${1:-}" == "--force" ]]
}

install_jq() {
  if ! is_installed jq || force_enabled "${1:-}"; then
    sudo curl -fsSL https://github.com/jqlang/jq/releases/latest/download/jq-linux-amd64 -o /usr/local/bin/jq
    sudo chmod +x /usr/local/bin/jq
  fi
}

install_yq() {
  if ! is_installed yq || force_enabled "${1:-}"; then
    sudo curl -fsSL https://github.com/mikefarah/yq/releases/latest/download/yq_linux_amd64 -o /usr/local/bin/yq
    sudo chmod +x /usr/local/bin/yq
  fi
}

install_tools() {
  install_jq --force
  install_yq --force
}

sync_changes() {
  local path="$1"

  git config user.name "github-actions[bot]"
  git config user.email "41898282+github-actions[bot]@users.noreply.github.com"

  git add "$path"

  if ! git diff --cached --quiet; then
    git commit -m "Updated on $(TZ=Asia/Shanghai date '+%F %T %z')"
    git pull --rebase
    git push
  fi
}
