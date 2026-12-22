#!/bin/sh
# ============================================================
# healthcheck.sh — dual-process health probe for the
# single-container (solution_app) deployment.
#
# Compose only supports a single healthcheck command, but we
# need to verify BOTH the API and UI processes are up and
# responding.  This script does both in sequence.
#
# Exit codes:
#   0  — both processes healthy
#   1  — one or both processes unhealthy
#
# Used as:
#   healthcheck:
#     test: ["CMD", "/app/healthcheck.sh"]
# ============================================================

set -e

API_PORT="${GLOW_API_PORT:-50000}"
{%- if cookiecutter.__ui_framework != "none" %}
UI_PORT="${GLOW_UI_PORT:-50001}"
{%- endif %}

status=0

# Check API
curl --silent --fail --max-time 5 "http://localhost:${API_PORT}/health" > /dev/null || {
    echo "API health check failed on port ${API_PORT}" >&2
    status=1
}
{% if cookiecutter.__ui_framework != "none" %}
# Check UI
curl --silent --fail --max-time 5 "http://localhost:${UI_PORT}/health" > /dev/null || {
    echo "UI health check failed on port ${UI_PORT}" >&2
    status=1
}
{% endif %}
exit "$status"
