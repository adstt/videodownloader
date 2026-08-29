#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 1 ]]; then
  echo "Usage: $0 /path/to/exported-instagram-cookies.txt" >&2
  exit 2
fi

source_file=$1
project_dir=$(cd "$(dirname "$0")/.." && pwd)
secrets_dir="$project_dir/secrets"
target_file="$secrets_dir/instagram-cookies.txt"

if [[ ! -f "$source_file" || ! -s "$source_file" ]]; then
  echo "Cookie export is missing or empty: $source_file" >&2
  exit 1
fi

if ! head -n 1 "$source_file" | grep -q "Netscape HTTP Cookie File"; then
  echo "Cookie export is not in Netscape cookies.txt format." >&2
  exit 1
fi

if ! awk -F '\t' '$1 ~ /(^|\.)instagram\.com$/ && $6 == "sessionid" && length($7) > 0 {found=1} END {exit !found}' "$source_file"; then
  echo "Cookie export does not contain an authenticated Instagram session." >&2
  exit 1
fi

mkdir -p "$secrets_dir"
temporary_file=$(mktemp "$secrets_dir/instagram-cookies.new.XXXXXX")
cleanup() {
  rm -f "$temporary_file"
}
trap cleanup EXIT

cp "$source_file" "$temporary_file"
chmod 600 "$temporary_file"
mv -f "$temporary_file" "$target_file"
trap - EXIT

echo "Installed authenticated Instagram cookies at $target_file with mode 600."
echo "Cookie values were not printed. Run the normal Lightsail deployment to publish the replacement."
