#!/bin/sh
# Applies the Home Assistant App options as Trilium environment variables and
# then starts Trilium with the upstream start script. A variable overrides the
# same key in config.ini, so only values that differ from Trilium's default are
# set; an existing config.ini keeps working while the options stay at default.
set -eu

options="${TRILIUM_DATA_DIR:-/home/node/trilium-data}/options.json"

if [ -f "${options}" ]; then
  # The Supervisor has validated the types; the script still accepts only
  # integers and booleans, so the generated export lines are safe to eval.
  exports="$(node --input-type=module - "${options}" <<'EOF'
import { readFileSync } from "node:fs";

const options = JSON.parse(readFileSync(process.argv[2], "utf8"));
// [option, variable, Trilium default, conversion]
const settings = [
  ["log_retention_days", "TRILIUM_LOGGING_RETENTIONDAYS", 90, (days) => days],
  ["session_days", "TRILIUM_SESSION_COOKIEMAXAGE", 21, (days) => days * 86400],
  ["backend_scripting", "TRILIUM_SECURITY_BACKEND_SCRIPTING_ENABLED", false, (on) => on],
  ["sql_console", "TRILIUM_SECURITY_SQL_CONSOLE_ENABLED", false, (on) => on],
  // Every App on the internal Home Assistant network, not only Ingress.
  ["trust_internal_proxies", "TRILIUM_NETWORK_TRUSTEDREVERSEPROXY", false, () => "172.30.32.0/23"],
];

for (const [key, name, fallback, convert] of settings) {
  const value = options[key];
  if (!Number.isInteger(value) && typeof value !== "boolean") continue;
  if (value === fallback) continue;
  console.log(`export ${name}='${convert(value)}'`);
  console.error(`App option ${key}: ${value}`);
}
EOF
)"
  eval "${exports}"
fi

cd /usr/src/app
exec sh ./start-docker.sh
