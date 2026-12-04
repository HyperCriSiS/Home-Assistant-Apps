#!/bin/sh
# Applies the Home Assistant App options as Trilium environment variables and
# then starts Trilium with the upstream start script. Trilium reads these
# variables before its config.ini, so the App options always win.
set -eu

options="${TRILIUM_DATA_DIR:-/home/node/trilium-data}/options.json"

if [ -f "${options}" ]; then
  # The Supervisor has validated the types; the script still accepts only
  # integers and booleans, so the generated export lines are safe to eval.
  exports="$(node --input-type=module - "${options}" <<'EOF'
import { readFileSync } from "node:fs";

const options = JSON.parse(readFileSync(process.argv[2], "utf8"));
const settings = [
  ["log_retention_days", "TRILIUM_LOGGING_RETENTIONDAYS", (days) => days],
  ["session_days", "TRILIUM_SESSION_COOKIEMAXAGE", (days) => days * 86400],
  ["backend_scripting", "TRILIUM_SECURITY_BACKEND_SCRIPTING_ENABLED", (on) => on],
  ["sql_console", "TRILIUM_SECURITY_SQL_CONSOLE_ENABLED", (on) => on],
  // Every App on the internal Home Assistant network, not only Ingress.
  ["trust_internal_proxies", "TRILIUM_NETWORK_TRUSTEDREVERSEPROXY", (on) => (on ? "172.30.32.0/23" : null)],
];

for (const [key, name, convert] of settings) {
  const value = options[key];
  if (!Number.isInteger(value) && typeof value !== "boolean") continue;
  const converted = convert(value);
  if (converted === null) continue;
  console.log(`export ${name}='${converted}'`);
  console.error(`App option ${key}: ${value}`);
}
EOF
)"
  eval "${exports}"
fi

cd /usr/src/app
exec sh ./start-docker.sh
