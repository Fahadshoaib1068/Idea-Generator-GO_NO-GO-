#!/bin/sh
# Write the runtime configuration from the environment (Description: API address set at runtime).
set -eu
cat > /usr/share/nginx/html/config.js <<CONFIG
window.__CONFIG__ = { apiBase: "${API_BASE}" };
CONFIG
