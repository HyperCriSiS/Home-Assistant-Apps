# Trilium Notes documentation

## 🚀 Getting started

1. Start the App and open **Trilium Notes** in the Home Assistant sidebar.
2. Complete Trilium's initial setup and choose a strong password.
3. Change the options below only when you need them. The defaults match Trilium's own defaults.

The container follows the Home Assistant system timezone. Options take effect after a restart of
the App. An option overrides the same setting in Trilium's `config.ini` only when it differs from
Trilium's default.

## ⚙️ App options

```yaml
backend_scripting: false
sql_console: false
session_days: 21
log_retention_days: 90
trust_internal_proxies: false
```

### `backend_scripting`

Default `false`. Allows scripts that run on the Trilium server: scheduled scripts, scripts started
by events and custom API endpoints. Frontend scripts in the browser work without this option.

Backend scripts have full access to the App container, its data and the network, including
running commands. Enable it only if every Trilium user is trusted.

### `sql_console`

Default `false`. Enables the SQL console in Trilium, which reads and changes the database
directly. Create a Home Assistant backup before you change data with it.

### `session_days`

Default `21`, allowed `1` to `3650`. How many days a login with **Remember me** stays valid.

### `log_retention_days`

Default `90`, allowed `1` to `3650`. How many days Trilium keeps its daily log files. Older files
are deleted by Trilium. Logs are never part of Home Assistant backups.

### `trust_internal_proxies`

Default `false`. Trilium reads the real client address from `X-Forwarded-For` only when the
request comes from a trusted proxy. By default that is Home Assistant Ingress at `172.30.32.2`.

Enable this option when a reverse proxy App such as Nginx Proxy Manager or Caddy forwards to
Trilium. Trilium then trusts every App on the internal Home Assistant network `172.30.32.0/23`,
logs the real client addresses and rate limits failed logins per client instead of per proxy.
Leave it off otherwise, because any App on that network could then claim another client address.

## 🔄 Desktop and mobile sync

The Trilium desktop and mobile apps cannot sync through Ingress or the Home Assistant Cloud
remote URL, because every Ingress request needs a Home Assistant login. They need one of these
direct paths to Trilium:

- **Local network:** enter a port for `8080/tcp` under **Settings → Apps → Trilium Notes →
  Configuration → Network**, then use `http://<Home Assistant address>:<port>` as the sync
  server. The traffic is not encrypted, and only Trilium's own login protects it. Set the Trilium
  password through Ingress before you open the port, because Trilium's setup page is open to
  anyone until the first password is set. Never forward this port to the internet.
- **Local network and on the road, encrypted (recommended):** a reverse proxy App such as Nginx
  Proxy Manager or Caddy with a TLS certificate forwards to `http://83d84113-trilium:8080` over
  the internal Home Assistant network. Port `8080` stays closed. Enable
  [`trust_internal_proxies`](https://github.com/HyperCriSiS/Home-Assistant-Apps/blob/main/TriliumNext%20Notes/DOCS.md#trust_internal_proxies)
  so Trilium sees the real client addresses. A proxy App that runs in the host network cannot
  resolve this hostname; point it at the host port instead.

The hostname `83d84113-trilium` applies to the stable repository. Installations added through the
former `Home-Assistant-Addons` URL use `75051d58-trilium`. In other cases, take the App slug from
the address of the App page in Home Assistant, for example `83d84113_trilium`, and replace the
underscore with a hyphen.

Desktop and mobile clients must run the same Trilium version as the App, otherwise sync stops
until they match.

## 💾 Data and backups

| Container path | Content | In Home Assistant backups |
| --- | --- | --- |
| `/home/node/trilium-data/document.db` | Notes, attachments and settings | yes |
| `/home/node/trilium-data/backup/` | Trilium's own database backups (**Options → Backup**) | yes |
| `/home/node/trilium-data/log/` | Daily log files | no |

The App uses cold backups: Home Assistant stops Trilium briefly while the backup is created, so
the SQLite database is always captured in a consistent state.

## 🩺 Troubleshooting

- The App log lists every option that differs from Trilium's default at startup, for example
  `App option session_days: 30`.
- If the App does not start after you changed an option, set the option back and check the App
  log.
- If a sync client cannot connect, check that port `8080/tcp` or the reverse proxy is set up as
  described in
  [Desktop and mobile sync](https://github.com/HyperCriSiS/Home-Assistant-Apps/blob/main/TriliumNext%20Notes/DOCS.md#-desktop-and-mobile-sync)
  and that client and App run the same Trilium version.
