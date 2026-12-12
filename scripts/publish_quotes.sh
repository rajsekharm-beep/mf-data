#!/usr/bin/env bash
# Publishes quotes.json alone as a one-file commit on the 'quotes' branch (small and fast; the big data branch is not touched).
set -euo pipefail
rm -rf quotes_out && mkdir quotes_out && cp quotes.json quotes_out/
cd quotes_out
git init -q -b quotes
git config user.name "mf-data bot"
git config user.email "actions@users.noreply.github.com"
git add -A
git commit -q -m "quotes $(date -u +%FT%TZ)"
git remote add origin "https://x-access-token:${GITHUB_TOKEN}@github.com/${GITHUB_REPOSITORY}.git"
git push -q -f origin quotes
