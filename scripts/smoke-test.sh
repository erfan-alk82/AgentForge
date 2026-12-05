#!/usr/bin/env sh
# Smoke-test a running AgentForge Docker stack (docker compose up -d).
#
#   sh scripts/smoke-test.sh [base-url]      # default http://127.0.0.1:8080
#
# Checks the UI, the API through the nginx proxy, security headers, and that
# the API itself is not published on the host. Exits non-zero on failure.
set -eu

BASE_URL="${1:-http://127.0.0.1:8080}"
FAILURES=0

pass() { printf '  ok   %s\n' "$1"; }
fail() { printf '  FAIL %s\n' "$1"; FAILURES=$((FAILURES + 1)); }

check() { # description, command...
    description="$1"; shift
    if "$@" >/dev/null 2>&1; then pass "$description"; else fail "$description"; fi
}

wait_for_health() {
    attempts=0
    until curl -fsS "$BASE_URL/health" >/dev/null 2>&1; do
        attempts=$((attempts + 1))
        if [ "$attempts" -ge 60 ]; then
            echo "Stack did not become healthy at $BASE_URL"; exit 1
        fi
        sleep 2
    done
}

echo "Smoke-testing $BASE_URL"
wait_for_health

headers="$(curl -fsSI "$BASE_URL/")"
check "UI serves index.html" sh -c "curl -fsS '$BASE_URL/' | grep -q '<div id=\"root\">'"
check "API health through proxy" sh -c "curl -fsS '$BASE_URL/health' | grep -q '\"ok\"'"
check "API status reports container mode" \
    sh -c "curl -fsS '$BASE_URL/api/v1/status' | grep -q '\"in_container\":true'"
check "Content-Security-Policy header" sh -c "printf '%s' \"\$0\" | grep -qi 'content-security-policy'" "$headers"
check "X-Frame-Options DENY" sh -c "printf '%s' \"\$0\" | grep -qi 'x-frame-options: DENY'" "$headers"
check "nginx version hidden" sh -c "! printf '%s' \"\$0\" | grep -qi 'server: nginx/'" "$headers"
check "Unknown run returns structured 404" \
    sh -c "curl -sS '$BASE_URL/api/v1/runs/missing' | grep -q '\"run_not_found\"'"
check "Cross-site POST is rejected" sh -c "curl -sS -o /dev/null -w '%{http_code}' -X POST \
    -H 'Origin: https://evil.example' -H 'Content-Type: application/json' -d '{}' \
    '$BASE_URL/api/v1/providers' | grep -q 403"

if command -v docker >/dev/null 2>&1; then
    # A published port shows as "host:port->8000/tcp"; an internal one as "8000/tcp".
    check "API port not published on the host" \
        sh -c "! docker compose ps backend --format '{{.Ports}}' | grep -q -- '->'"
fi

if [ "$FAILURES" -gt 0 ]; then
    echo "$FAILURES check(s) failed"; exit 1
fi
echo "All smoke checks passed"
