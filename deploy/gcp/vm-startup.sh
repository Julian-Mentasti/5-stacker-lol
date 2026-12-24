#!/usr/bin/env bash
# Idempotent VM bootstrap script for 5-Stack Coordinator on Debian 12 (GCP e2-micro).
# Reads non-secret config from instance metadata and secrets from GCP Secret Manager.

set -euo pipefail

APP_DIR="/opt/5-stacker-lol"
META_URL="http://metadata.google.internal/computeMetadata/v1/instance/attributes"

get_meta() {
  local key="$1"
  local default_val="${2:-}"
  local val
  val="$(curl -sf -H "Metadata-Flavor: Google" "${META_URL}/${key}" 2>/dev/null || true)"
  if [[ -n "$val" ]]; then
    printf '%s' "$val"
  else
    printf '%s' "$default_val"
  fi
}

get_secret_optional() {
  local secret_name="$1"
  if [[ -z "$secret_name" ]]; then
    return 0
  fi
  gcloud secrets versions access latest --secret="$secret_name" 2>/dev/null || true
}

# 1. Install Docker + Compose plugin + git if not already installed
if ! command -v docker >/dev/null 2>&1; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -y
  apt-get install -y ca-certificates curl gnupg git
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/debian/gpg | gpg --dearmor -o /etc/apt/keyrings/docker.gpg
  chmod a+r /etc/apt/keyrings/docker.gpg
  echo \
    "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/debian \
    $(. /etc/os-release && echo "$VERSION_CODENAME") stable" > /etc/apt/sources.list.d/docker.list
  apt-get update -y
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
  systemctl enable --now docker
fi

# 2. Fetch configuration from VM metadata
REPO_URL="$(get_meta repo-url https://github.com/jgdclima/5-stacker-lol.git)"
GIT_BRANCH="$(get_meta git-branch main)"
GROUP_NAME="$(get_meta group-name '5-Stack Squad')"
COORDINATION_CHANNEL="$(get_meta coordination-channel 5-stackers)"
ROSTER_ROLE="$(get_meta roster-role 'LoL Squad')"
SERVER_TIMEZONE="$(get_meta server-timezone America/New_York)"
RIOT_REGION="$(get_meta riot-region americas)"
GITHUB_REPO="$(get_meta github-repo '')"
DASHBOARD_LOCAL_SERVER="$(get_meta dashboard-local-server false)"

SECRET_DISCORD="$(get_meta secret-discord five-stacker-discord-token)"
SECRET_RIOT="$(get_meta secret-riot five-stacker-riot-key)"
SECRET_GITHUB="$(get_meta secret-github five-stacker-github-token)"

# 3. Clone or update repository while preserving persistent ./data
if [[ ! -d "${APP_DIR}/.git" ]]; then
  git clone --branch "$GIT_BRANCH" "$REPO_URL" "$APP_DIR"
else
  git -C "$APP_DIR" fetch origin "$GIT_BRANCH"
  git -C "$APP_DIR" checkout "$GIT_BRANCH"
  git -C "$APP_DIR" pull --ff-only origin "$GIT_BRANCH"
fi

mkdir -p "${APP_DIR}/data"

# 4. Pull secrets from GCP Secret Manager and write 0600 .env
DISCORD_BOT_TOKEN="$(get_secret_optional "$SECRET_DISCORD")"
RIOT_API_KEY="$(get_secret_optional "$SECRET_RIOT")"
GITHUB_TOKEN="$(get_secret_optional "$SECRET_GITHUB")"

if [[ -z "$DISCORD_BOT_TOKEN" ]]; then
  echo "[5-Stacker Startup] ERROR: Could not read DISCORD_BOT_TOKEN from Secret Manager (${SECRET_DISCORD})."
  exit 1
fi

umask 077
cat > "${APP_DIR}/.env" <<EOF
DISCORD_BOT_TOKEN=${DISCORD_BOT_TOKEN}
RIOT_API_KEY=${RIOT_API_KEY}
GITHUB_TOKEN=${GITHUB_TOKEN}
GROUP_NAME=${GROUP_NAME}
COORDINATION_CHANNEL=${COORDINATION_CHANNEL}
ROSTER_ROLE=${ROSTER_ROLE}
SERVER_TIMEZONE=${SERVER_TIMEZONE}
RIOT_REGION=${RIOT_REGION}
GITHUB_REPO=${GITHUB_REPO}
DASHBOARD_LOCAL_SERVER=${DASHBOARD_LOCAL_SERVER}
DASHBOARD_PORT=8080
EOF
chmod 600 "${APP_DIR}/.env"

# 5. Build and launch container with restart: unless-stopped
cd "$APP_DIR"
docker compose up -d --build
echo "[5-Stacker Startup] Bot container is running."
