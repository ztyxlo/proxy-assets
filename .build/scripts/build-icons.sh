#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

# shellcheck disable=SC1091
source "$SCRIPT_DIR/lib/common.sh"

install_resvg() {
  if ! is_installed resvg || force_enabled "${1:-}"; then
    local url

    url=$(curl -fsSL https://api.github.com/repos/linebender/resvg/releases/latest \
      | jq -r '.assets[] | select(.name | test("resvg-linux-x86_64.tar.gz")) | .browser_download_url')

    curl -fsSL "$url" \
      | sudo tar -xz -C /usr/local/bin
  fi
}

init_icons_dir() {
  rm -rf icons
  mkdir -p icons
}

download_icons() {
  local def_f="$1"

  yq -r '.icons | to_entries[] | .key as $category | .value | to_entries[] | [$category, .key, .value] | @tsv' "$def_f" \
    | xargs -n3 -P10 sh -c 'curl -fsSL --retry 3 "$3" --create-dirs -o "icons/$1/$2/$2.svg"' _      
}

convert_icons() {
  find icons -type f -name '*.svg' -print0 \
    | xargs -0 -P10 -I{} sh -c 'resvg -w 64 "$1" "${1%.svg}.png"' _ {}
}

build_icons() {
  local def_f=".build/defs/icons.yaml"

  install_tools
  install_resvg --force
  init_icons_dir
  download_icons "$def_f"
  convert_icons
}

main() {
  local sync=false

  for arg in "$@"; do
    case "$arg" in
      -s|--sync)
        sync=true
        ;;
      *)
        return 1
        ;;
    esac
  done

  build_icons

  if [[ "$sync" == true ]]; then
    sync_changes "icons"
  fi
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  main "$@"
fi
