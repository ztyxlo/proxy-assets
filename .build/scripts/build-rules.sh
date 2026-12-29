#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

# shellcheck disable=SC1091
source "$SCRIPT_DIR/lib/common.sh"

install_mihomo() {
  if ! is_installed mihomo || force_enabled "${1:-}"; then
    local url tmp

    url=$(curl -fsSL https://api.github.com/repos/MetaCubeX/mihomo/releases \
      | jq -r '.[] | select(.prerelease == true) | .assets[] | select(.name | test("mihomo-linux-amd64-v3-alpha-.*\\.gz")) | .browser_download_url' \
      | head -n1)

    tmp=$(mktemp)

    curl -fsSL "$url" | gunzip -c > "$tmp"

    sudo cp "$tmp" /usr/local/bin/mihomo
    sudo chmod 755 /usr/local/bin/mihomo

    rm -f "$tmp"
  fi
}

install_sing_box() {
  if ! is_installed sing-box || force_enabled "${1:-}"; then
    local url

    url=$(curl -fsSL https://api.github.com/repos/SagerNet/sing-box/releases \
      | jq -r '.[] | select(.prerelease == true) | .assets[] | select(.name | test("sing-box-.*-alpha.*-linux-amd64\\.tar\\.gz")) | .browser_download_url' \
      | head -n1)

    curl -fsSL "$url" \
      | sudo tar -xz -C /usr/local/bin --strip-components=1 --wildcards \
        "*/sing-box" "*/libcronet.so"
  fi
}

install_client() {
  local client="$1"

  case "$client" in
    mihomo)
      install_mihomo --force
      ;;
    sing-box)
      install_sing_box --force
      ;;
    surge)
      ;;
  esac
}

init_rules_dir() {
  local client="$1"
  local def_f="$2"
  local rules_dir="rules/$client"

  rules=$(yq -r '.rules | to_entries[] | select(.value | length > 0) | .key' "$def_f")
  [[ -z "$rules" ]] && return 0

  case "$client" in
    mihomo|surge)
      while IFS= read -r rule; do
        types=$(yq -r ".rules[\"$rule\"] | keys | .[]" "$def_f")

        while IFS= read -r type; do
          mkdir -p "$rules_dir/$rule/$type"
        done <<< "$types"

        mkdir -p "$rules_dir/$rule/all-in-one"
      done <<< "$rules"
      ;;
    sing-box)
      while IFS= read -r rule; do
        mkdir -p "$rules_dir/$rule"
      done <<< "$rules"
      ;;
  esac
}

download_rules() {
  local client="$1"
  local def_f="$2"
  local src_dir="$3"

  rules=$(yq -r '.rules | to_entries[] | select(.value | length > 0) | .key' "$def_f")
  [[ -z "$rules" ]] && return 0

  while IFS= read -r rule; do
    case "$client" in
      mihomo|surge)
        types=$(yq -r ".rules[\"$rule\"] | keys | .[]" "$def_f")

        while IFS= read -r type; do
          sources=$(yq -r ".rules[\"$rule\"][\"$type\"].remote // {} | to_entries[] | [.key, .value] | @tsv" "$def_f")
          [[ -z "$sources" ]] && continue

          target_dir="$src_dir/$rule/$type"

          while IFS=$'\t' read -r source url; do
            ext="${url##*.}"

            mkdir -p "$target_dir"
            curl -fsSL --retry 3 "$url" -o "$target_dir/$source.$ext"
          done <<< "$sources"
        done <<< "$types"
        ;;
      sing-box)
        sources=$(yq -r ".rules[\"$rule\"].remote // {} | to_entries[] | [.key, .value] | @tsv" "$def_f")
        [[ -z "$sources" ]] && continue

        target_dir="$src_dir/$rule"

        while IFS=$'\t' read -r source url; do
          ext="${url##*.}"

          mkdir -p "$target_dir"
          curl -fsSL --retry 3 "$url" -o "$target_dir/$source.$ext"
        done <<< "$sources"
        ;;
    esac
  done <<< "$rules"
}

generate_rules() {
  local client="$1"
  local def_f="$2"
  local src_dir="$3"

  rules=$(yq -r '.rules | to_entries[] | select(.value | length > 0) | .key' "$def_f")
  [[ -z "$rules" ]] && return 0

  while IFS= read -r rule; do
    case "$client" in
      mihomo|surge)
        types=$(yq -r ".rules[\"$rule\"] | keys | .[]" "$def_f")

        while IFS= read -r type; do
          inline=$(yq -r ".rules[\"$rule\"][\"$type\"].inline // [] | .[]" "$def_f")
          excludes=$(yq -r ".rules[\"$rule\"][\"$type\"].excludes // [] | .[]" "$def_f")
          global_includes=$(yq -r ".global-rules[\"$type\"].includes // [] | .[]" "$def_f")
          global_excludes=$(yq -r ".global-rules[\"$type\"].excludes // [] | .[]" "$def_f")

          target_dir="$src_dir/$rule/$type"

          mkdir -p "$target_dir"

          [[ -n "$inline" ]] && printf '%s\n' "$inline" > "$target_dir/inline.list"
          [[ -n "$excludes" ]] && printf '%s\n' "$excludes" > "$target_dir/excludes.list"
          [[ -n "$global_includes" ]] && printf '%s\n' "$global_includes" > "$target_dir/global-includes.list"
          [[ -n "$global_excludes" ]] && printf '%s\n' "$global_excludes" > "$target_dir/global-excludes.list"
        done <<< "$types"
        ;;
      sing-box)
        inline=$(yq -o=json ".rules[\"$rule\"].inline // []" "$def_f")
        excludes=$(yq -o=json ".rules[\"$rule\"].excludes // []" "$def_f")
        global_includes=$(yq -o=json ".global-rules.includes // []" "$def_f")
        global_excludes=$(yq -o=json ".global-rules.excludes // []" "$def_f")

        target_dir="$src_dir/$rule"

        mkdir -p "$target_dir"

        [[ "$inline" != "[]" ]] && printf '%s\n' "$inline" > "$target_dir/inline.json"
        [[ "$excludes" != "[]" ]] && printf '%s\n' "$excludes" > "$target_dir/excludes.json"
        [[ "$global_includes" != "[]" ]] && printf '%s\n' "$global_includes" > "$target_dir/global-includes.json"
        [[ "$global_excludes" != "[]" ]] && printf '%s\n' "$global_excludes" > "$target_dir/global-excludes.json"
        ;;
    esac
  done <<< "$rules"
  return 0
}

process_rules() {
  local client="$1"
  local src_dir="$2"
  local dst_dir="$3"

  python3 .build/scripts/rules/process.py "$client" "$src_dir" "$dst_dir"
}

compile_rules() {
  local client="$1"
  local rules_dir="rules/$client"

  case "$client" in
    mihomo)
      for type in domain ipcidr; do
        for rule_f in "$rules_dir"/*/"$type"/*.list; do
          [[ -f "$rule_f" ]] || continue

          name="${rule_f%.list}"

          mihomo convert-ruleset "$type" text "$rule_f" "$name.mrs"
        done
      done
      ;;
    sing-box)
      for rule_f in "$rules_dir"/*/*.json; do
        [[ -f "$rule_f" ]] || continue

        name="${rule_f%.json}"

        sing-box rule-set compile --output "$name.srs" "$rule_f"
      done
      ;;
    surge)
      ;;
  esac
}

build_rules() {
  local client="$1"
  local def_f=".build/defs/rules/$client.yaml"
  local src_dir=".build/tmp/rules/$client"
  local dst_dir="rules/$client"

  install_client "$client"

  rm -rf -- "$src_dir" "$dst_dir"

  init_rules_dir "$client" "$def_f"
  download_rules "$client" "$def_f" "$src_dir"
  generate_rules "$client" "$def_f" "$src_dir"
  process_rules "$client" "$src_dir" "$dst_dir"
  compile_rules "$client"
}

main() {
  local client=""
  local sync=false

  for arg in "$@"; do
    case "$arg" in
      mihomo|sing-box|surge)
        if [[ -n "$client" ]]; then
          return 1
        fi
        client="$arg"
        ;;
      -s|--sync)
        sync=true
        ;;
      *)
        return 1
        ;;
    esac
  done

  install_tools

  if [[ -n "$client" ]]; then
    build_rules "$client"

    if [[ "$sync" == true ]]; then
      sync_changes "rules/$client"
    fi
  else
    for client in mihomo sing-box surge; do
      build_rules "$client"
    done

    if [[ "$sync" == true ]]; then
      sync_changes rules
    fi
  fi
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  main "$@"
fi
