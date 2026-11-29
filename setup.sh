#!/usr/bin/env bash
# One-time setup of PharmNetix on macOS or Linux (Windows: use setup.ps1).
#
#   ./setup.sh             check tools, install packages, start the Docker stack
#   ./setup.sh --no-start  install packages only
#
# Needs: Git, Node.js 20.19+ (or 22.12+), uv, Docker with the compose plugin.
# Missing tools are listed with install hints; the script does not install system packages.
# Safe to run again.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
COMPOSE="$ROOT/infra/docker-compose.yml"
NO_START=0
[[ "${1:-}" == "--no-start" ]] && NO_START=1

step() { printf '\n\033[36m==> %s\033[0m\n' "$1"; }
ok()   { printf '    \033[32mOK\033[0m  %s\n' "$1"; }
fail() { printf '    \033[31m!!\033[0m  %s\n' "$1"; exit 1; }

step "Checking tools"
missing=0
need() {
  if command -v "$1" >/dev/null 2>&1; then ok "$1 found"; else
    printf '    \033[33mmissing\033[0m %s  ->  %s\n' "$1" "$2"; missing=1; fi
}
need git    "https://git-scm.com/downloads"
need node   "https://nodejs.org (LTS)  or  nvm install --lts"
need uv     "curl -LsSf https://astral.sh/uv/install.sh | sh"
need docker "https://docs.docker.com/get-docker/"
[[ $missing -eq 0 ]] || fail "Install the missing tools above, then run this script again."

node -e 'const [a,b]=process.versions.node.split(".").map(Number);
  process.exit((a===20&&b>=19)||(a===22&&b>=12)||a>22||(a>20&&a<22)?0:1)' \
  || fail "Node.js $(node -v) is too old. Vite needs 20.19+ or 22.12+."
ok "Node.js $(node -v)"

step "Installing JavaScript packages (npm ci)"
(cd "$ROOT" && npm ci --no-audit --no-fund)
ok "node_modules ready"

step "Installing backend Python packages (uv sync)"
(cd "$ROOT/backend" && uv sync)
ok "backend/.venv ready"

if [[ $NO_START -eq 1 ]]; then
  printf '\nDone (containers not started because of --no-start).\n'; exit 0
fi

step "Building and starting PostgreSQL, Redis and the API"
docker info >/dev/null 2>&1 || fail "Docker is not running. Start Docker, then run this script again."
docker compose -f "$COMPOSE" up -d --build

printf '    Waiting for the API (database migrations run automatically) ...\n'
for _ in $(seq 1 60); do
  if curl -sf http://127.0.0.1:8000/api/v1/ready | grep -q '"ready"'; then
    ok "API ready at http://127.0.0.1:8000/api/v1/docs"; break
  fi
  sleep 3
done
curl -sf http://127.0.0.1:8000/api/v1/ready >/dev/null \
  || fail "The API did not become ready. Logs: docker compose -f infra/docker-compose.yml logs api"

step "Owner account"
read -r -p "    Create the first owner account now? (y/N) " answer
if [[ "$answer" =~ ^[yY] ]]; then
  read -r -p "    Username (e.g. owner): " username
  read -r -p "    Full name: " full_name
  docker compose -f "$COMPOSE" exec api python -m app.cli create-owner \
    --username "$username" --full-name "$full_name"
else
  echo '    Skipped. Later: docker compose -f infra/docker-compose.yml exec api python -m app.cli create-owner --username owner --full-name "Your Name"'
fi

printf '\n\033[32mSetup complete.\033[0m\n'
echo "  Start the admin portal:  npm run dev:admin   then open http://localhost:5173"
echo "  Stop the stack:          docker compose -f infra/docker-compose.yml down"
echo "  Run backend tests:       cd backend && uv run pytest"
