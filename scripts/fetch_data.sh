#!/usr/bin/env bash
# Downloads the current 'data' branch into ./data_repo (or creates an empty folder on the first run).
set -euo pipefail
URL="https://x-access-token:${GITHUB_TOKEN}@github.com/${GITHUB_REPOSITORY}.git"
rm -rf data_repo
if git ls-remote --exit-code --heads "$URL" data >/dev/null 2>&1; then
  git clone -q --depth 1 --branch data "$URL" data_repo
else
  mkdir data_repo
fi
