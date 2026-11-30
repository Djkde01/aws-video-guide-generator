#!/usr/bin/env bash
# Builds the web app against the deployed API and uploads it to the site bucket.
# Run after `cdk deploy`, with the authorized profile: AWS_PROFILE="$AWS_PROFILE" scripts/deploy-web.sh
set -euo pipefail

: "${AWS_PROFILE:?set AWS_PROFILE to the profile the owner authorized}"

repo=$(cd "$(dirname "$0")/.." && pwd)
region=us-west-2

output() {
  aws cloudformation describe-stacks --region "$region" --stack-name VideoGuide \
    --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text
}

api=$(output ApiUrl)
bucket=$(output SiteBucket)
if [ -z "$api" ] || [ "$api" = "None" ] || [ -z "$bucket" ] || [ "$bucket" = "None" ]; then
  echo "deploy-web: the VideoGuide stack has no ApiUrl or SiteBucket output; run cdk deploy first" >&2
  exit 1
fi

(cd "$repo/web" && VITE_API_URL="$api" pnpm exec vite build)

# Built assets have hashed names, so they never change; the page that names them always may.
# The new assets go up first and the old ones go last, so a page loaded meanwhile still works.
aws s3 sync "$repo/web/dist" "s3://$bucket" --region "$region" --only-show-errors \
  --exclude index.html --cache-control "public, max-age=31536000, immutable"
aws s3 cp "$repo/web/dist/index.html" "s3://$bucket/index.html" --region "$region" --only-show-errors \
  --cache-control "no-cache"
aws s3 sync "$repo/web/dist" "s3://$bucket" --region "$region" --only-show-errors --delete \
  --exclude index.html --cache-control "public, max-age=31536000, immutable"

echo "deploy-web: $(output SiteUrl)"
