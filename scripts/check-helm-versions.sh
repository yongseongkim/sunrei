#!/usr/bin/env bash
set -euo pipefail

CHART="deploy/helm/Chart.yaml"
VALUES="deploy/helm/values.yaml"

version=$(sed -n 's/^version: *//p' "$CHART" | tr -d '"'\'' ')
app_version=$(sed -n 's/^appVersion: *//p' "$CHART" | tr -d '"'\'' ')

if [[ ! "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "Chart.yaml version must be semver without 'v' prefix, got: '$version'" >&2
  exit 1
fi

if [[ "$app_version" != "v${version}" ]]; then
  echo "Chart.yaml appVersion must be 'v${version}', got: '$app_version'" >&2
  exit 1
fi

tags=$(sed -n '/^images:/,/^[^ ]/{s/^    tag: *//p;}' "$VALUES" | tr -d '"'\'' ')
if [[ -z "$tags" ]]; then
  echo "No image tags found under images: in $VALUES" >&2
  exit 1
fi

while IFS= read -r tag; do
  if [[ "$tag" != "$version" ]]; then
    echo "values.yaml image tag '$tag' does not match Chart.yaml version '$version'" >&2
    exit 1
  fi
done <<< "$tags"

echo "Helm versions OK: version=${version}, appVersion=${app_version}"
