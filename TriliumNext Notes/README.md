<p align="center"><img src="https://raw.githubusercontent.com/HyperCriSiS/Home-Assistant-Apps/main/TriliumNext%20Notes/icon.png" alt="Trilium Notes icon" width="128"></p>

# Trilium Notes

**Self-hosted hierarchical notes and personal knowledge base inside Home Assistant.**

[![Validate Trilium](https://github.com/HyperCriSiS/Home-Assistant-Apps/actions/workflows/validate.yml/badge.svg?branch=main)](https://github.com/HyperCriSiS/Home-Assistant-Apps/actions/workflows/validate.yml)
[![Trilium version](https://img.shields.io/badge/Trilium-v0.108.0-6E56CF)](https://github.com/TriliumNext/Trilium/releases/tag/v0.108.0)
![Architecture amd64](https://img.shields.io/badge/amd64-supported-success)
![Architecture aarch64](https://img.shields.io/badge/aarch64-supported-success)
![Home Assistant](https://img.shields.io/badge/Home%20Assistant-App-41BDF5?logo=homeassistant&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-blue)

This Home Assistant App runs [Trilium Notes](https://github.com/TriliumNext/Trilium), a hierarchical note-taking application for building a personal knowledge base. It supports rich text and Markdown, encryption, synchronization, scripting, and extensive organization features.

> [!IMPORTANT]
> Home Assistant Apps require **Home Assistant OS** or a **Supervised** installation. Older Home Assistant versions may still use the term **Add-ons** instead of **Apps**.

## 📦 Installation

### Stable

[![Add stable repository to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FHyperCriSiS%2FHome-Assistant-Apps)

1. Add the stable repository using the button above.
2. Install **Trilium Notes** from the App store.
3. Start the App and open its web interface through Home Assistant Ingress.
4. Complete Trilium's initial setup and choose a strong password.

**Existing Trilium installations:** If you originally added `Home-Assistant-Addons`, keep the existing repository entry. GitHub redirects it to this repository so updates can continue. Do not remove/re-add it or register both the old and new URLs, as Home Assistant assigns them different repository IDs.

### Development testing

To test the current `dev-trilium` candidate before it is promoted to `main`, add the shared generated
development store:

[![Add development repository to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FHyperCriSiS%2FHome-Assistant-Apps%23dev-store)

```text
https://github.com/HyperCriSiS/Home-Assistant-Apps#dev-store
```

The development App is shown as **Trilium Notes (Dev)** under
**HyperCriSiS Apps (Dev)**, so it can be distinguished from the stable App at a glance.

> [!WARNING]
> Development builds may contain breaking changes. Create a Home Assistant backup before
> testing a development update.

## ⚙️ Configuration

The App works without configuration. The container follows the Home Assistant system timezone. Optional settings for backend scripts, the SQL console, the login duration, the log retention and reverse proxy Apps are described in the [documentation](https://github.com/HyperCriSiS/Home-Assistant-Apps/blob/main/TriliumNext%20Notes/DOCS.md#-app-options).

## 💾 Data and backups

Persistent data is stored in `/home/node/trilium-data` and mapped to the Home Assistant App data volume. Home Assistant backups include this directory. The App uses **cold backups**: Home Assistant stops Trilium briefly while the backup is created, so the SQLite database is always captured in a consistent state. Trilium can also create its own backups under **Options → Backup**; these are stored in the same data volume and are therefore included in Home Assistant backups as well. Trilium's log files are excluded from Home Assistant backups.

Before upgrading, create a current Home Assistant backup. Database migrations are performed by Trilium during startup and downgrading across database schema versions may not be supported.

## 🌐 Network access

Ingress is enabled by default. Direct access on port `8080` is disabled by default on new installations; existing installations keep their network settings. Trilium trusts only the Home Assistant Ingress reverse proxy at `172.30.32.2` for forwarded client information instead of globally trusting arbitrary `X-Forwarded-For` headers. The `trust_internal_proxies` option extends this to reverse proxy Apps on the internal Home Assistant network.

The Trilium desktop and mobile apps cannot sync through Ingress, because every Ingress request needs a Home Assistant login. Two ways work:

- **Local network:** enter a host port for `8080/tcp` under **Settings → Apps → Trilium Notes → Configuration → Network**, for example `8080`, and use `http://<Home Assistant address>:<port>` as the sync server.
- **Encrypted, also on the road (recommended):** a reverse proxy App such as Nginx Proxy Manager forwards to Trilium over the internal Home Assistant network. Port `8080` stays closed.

The [sync section of the documentation](https://github.com/HyperCriSiS/Home-Assistant-Apps/blob/main/TriliumNext%20Notes/DOCS.md#-desktop-and-mobile-sync) describes both setups.

> [!TIP]
> Direct access on port `8080` bypasses Home Assistant authentication, is not encrypted and is protected only by Trilium's own login. Until the first login, the setup wizard is open to anyone who can reach the port, so set the Trilium password through Ingress first. Never forward the port to the internet.

## 🤖 AI and MCP server

Trilium includes an AI assistant and a built-in MCP server. Both are configured inside Trilium under **Options → AI / LLM**. The App needs no extra settings; the configuration is stored in the Trilium database and is part of Home Assistant backups.

The MCP server lets AI clients search, read, create, change and delete notes. It is disabled by default. To use it:

1. Enable the MCP server under **Options → AI / LLM**.
2. Create a token under **Options → ETAPI**. Every MCP request must send it as `Authorization: Bearer <token>`; a Trilium login session is not accepted.
3. Connect the client to `http://<hostname>:8080/mcp` using the Streamable HTTP transport.

MCP clients cannot use Home Assistant Ingress, because Ingress requires a Home Assistant login. The recommended setup is the [MCPHub App](https://github.com/HyperCriSiS/Home-Assistant-Apps/blob/main/MCPHub/DOCS.md#trilium-notes): it reaches Trilium over the internal Home Assistant network, so port `8080` stays closed and only MCPHub stores the token. MCPHub then offers the Trilium tools to your clients together with your other MCP servers. Connecting clients directly requires the host port `8080` (see [Network access](#-network-access)) and stores the token in every client.

Other Apps reach Trilium by its hostname. For the stable repository it is `83d84113-trilium`; installations added through the former `Home-Assistant-Addons` URL use `75051d58-trilium`. In other cases, take the App slug from the address of the App page in Home Assistant, for example `83d84113_trilium`, and replace the underscore with a hyphen.

## 🩺 Troubleshooting

- Review the App logs under **Settings → Apps → Trilium Notes → Logs**.
- If the interface does not load after an update, restart the App and clear the browser cache.
- If startup fails after an upgrade, restore the pre-upgrade backup and attach the complete log when opening an issue.

## 💬 Support

For App-specific issues, use the [issue tracker](https://github.com/HyperCriSiS/Home-Assistant-Apps/issues). For Trilium application issues, use the [upstream project](https://github.com/TriliumNext/Trilium/issues).

## 📄 License

This App packaging is licensed under the MIT License. Trilium Notes is licensed under the GNU Affero General Public License v3.0.
