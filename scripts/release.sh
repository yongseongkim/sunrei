#!/bin/bash

set -e

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

log_info() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

log_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

log_step() {
    echo -e "${BLUE}[STEP]${NC} $1"
}

check_git_status() {
    log_step "Checking git status and branch..."

    local current_branch=$(git rev-parse --abbrev-ref HEAD)
    if [ "$current_branch" != "main" ]; then
        log_error "Releases must be cut from 'main' (currently on '$current_branch')."
        exit 1
    fi

    local dirty=$(git status --porcelain | grep -v -E '(\.env$|\.env\.|application-prod\.conf$)' || true)
    if [ -n "$dirty" ]; then
        log_error "You have uncommitted or untracked changes. Please commit or stash them first."
        echo "$dirty"
        exit 1
    fi

    log_step "Fetching latest refs and tags from origin..."
    git fetch --tags origin

    local behind=$(git rev-list --count HEAD..origin/main)
    if [ "$behind" -gt 0 ]; then
        log_error "Local 'main' is behind 'origin/main' by $behind commit(s). Pull before releasing."
        exit 1
    fi

    local ahead=$(git rev-list --count origin/main..HEAD)
    if [ "$ahead" -gt 0 ]; then
        log_error "Local 'main' has $ahead unpushed commit(s). Push 'main' before releasing."
        exit 1
    fi

    local existing_head_tag=$(git tag --points-at HEAD | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' || true)
    if [ -n "$existing_head_tag" ]; then
        log_error "HEAD is already tagged with: $existing_head_tag"
        exit 1
    fi

    log_info "Branch 'main' is clean, synced with origin/main, and untagged"
}

get_latest_version() {
    local latest_tag=$(git tag -l | grep -E '^v?[0-9]+\.[0-9]+\.[0-9]+$' | sort -V | tail -1)

    # 함수 출력이 곧 반환값이므로 여기서는 로그를 찍지 않는다.
    echo "$latest_tag"
}

increment_version() {
    local version=$1

    version=${version#v}

    if [ -z "$version" ]; then
        echo "v0.0.1"
        return
    fi

    IFS='.' read -r major minor patch <<< "$version"

    patch=$((patch + 1))

    echo "v${major}.${minor}.${patch}"
}

check_tag_exists() {
    local tag=$1

    if git rev-parse "$tag" >/dev/null 2>&1; then
        log_error "Tag $tag already exists"
        exit 1
    fi
}


show_help() {
    cat << EOF
Usage: $0

Automated release script for Sunrei project

This script performs the following steps:
  1. Check for uncommitted changes (excluding .env files)
  2. Get latest semantic version from git tags
  3. Increment patch version (v1.2.3 -> v1.2.4)
  4. Create and push the git tag

After the tag is pushed:
  - GitHub Actions builds and pushes Docker images
  - GitHub Actions updates the Helm chart
  - ArgoCD detects chart changes and deploys

Prerequisites:
  - Git configured

Options:
  -h, --help        Show this help message

Examples:
  # Basic usage
  $0

Version Increment Logic:
  No tags       -> v0.0.1
  v1.2.3        -> v1.2.4
  v1.2.9        -> v1.2.10
  v2.0.99       -> v2.0.100

EOF
}

main() {
    log_info "=========================================="
    log_info "  Sunrei Release Automation Script"
    log_info "=========================================="
    echo ""

    check_git_status
    echo ""

    log_step "Getting latest version from git tags..."
    local current_version=$(get_latest_version)

    if [ -z "$current_version" ]; then
        log_warn "No semantic version tags found"
    else
        log_info "Latest version: $current_version"
    fi

    local next_version=$(increment_version "$current_version")

    if [ -z "$current_version" ]; then
        log_info "Starting from initial version: $next_version"
    else
        log_info "Version increment: $current_version -> $next_version"
    fi
    echo ""

    check_tag_exists "$next_version"

    log_warn "This will:"
    echo "  1. Create git tag: $next_version"
    echo "  2. Push the tag to origin"
    echo ""
    echo "  GitHub Actions will then:"
    echo "    - Build and push Docker images to GHCR"
    echo "    - Update Helm chart version to ${next_version#v}"
    echo "    - ArgoCD will auto-sync the deployment"
    echo ""
    read -p "Continue? (y/N): " -n 1 -r
    echo ""

    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        log_warn "Release cancelled"
        exit 0
    fi
    echo ""

    log_step "Creating tag $next_version..."
    git tag "$next_version"
    log_info "Tag $next_version created"

    log_step "Pushing tag to origin..."
    git push origin "$next_version"
    log_info "Tag pushed"
    echo ""

    log_info "=========================================="
    log_info "  Release initiated successfully!"
    log_info "=========================================="
    log_info "Version: $next_version"
    log_info ""
    log_info "GitHub Actions will now:"
    log_info "  1. Build and push Docker images"
    log_info "  2. Update Helm chart to ${next_version#v}"
    log_info "  3. ArgoCD will auto-sync the deployment"
    log_info ""
    log_info "Monitor progress:"
    log_info "  https://github.com/yongseongkim/sunrei/actions"
    echo ""
}

if [ "$1" = "-h" ] || [ "$1" = "--help" ]; then
    show_help
    exit 0
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

cd "$PROJECT_ROOT"

main
