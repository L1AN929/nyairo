#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
python="$root/vendor/hermes/.venv/bin/python"

migrate_from=""
args=("$@")
count=${#args[@]}
for ((i = 0; i < count; i++)); do
  arg=${args[i]}
  if [[ "$arg" == --migrate-from ]]; then
    if ((i + 1 < count)); then
      migrate_from=${args[i + 1]}
    fi
    break
  fi
  if [[ "$arg" == --migrate-from=* ]]; then
    migrate_from=${arg#--migrate-from=}
    break
  fi
done

if [[ ! -x "$python" ]]; then
  if [[ -n "$migrate_from" ]]; then
    old_python="$migrate_from/vendor/hermes/.venv/bin/python"
    if [[ -x "$old_python" ]]; then
      python="$old_python"
    fi
  fi
fi

if [[ ! -x "$python" ]]; then
  python=$(command -v python3 || true)
fi

if [[ -z "$python" ]]; then
  echo "需要 Python 3。请先按安装教程安装 uv 和 nyairo。" >&2
  exit 1
fi
exec "$python" "$root/scripts/update.py" "${args[@]}"
