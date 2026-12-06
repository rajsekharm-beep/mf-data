#!/usr/bin/env bash
# Publishes ./data_repo as a single fresh commit on the 'data' branch (keeps the repository small).
set -euo pipefail
MSG="${1:-data update}"
cd data_repo
rm -rf .git
git init -q -b data
git config user.name "mf-data bot"
git config user.email "actions@users.noreply.github.com"
git add -A
git commit -q -m "$MSG"
git remote add origin "https://x-access-token:${GITHUB_TOKEN}@github.com/${GITHUB_REPOSITORY}.git"
git push -q -f origin data
