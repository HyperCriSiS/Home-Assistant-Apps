<p align="center"><img src="https://raw.githubusercontent.com/HyperCriSiS/Home-Assistant-Apps/main/MCPHub/icon.png" alt="MCPHub icon" width="128"></p>

# MCPHub

**Manage multiple MCP servers from one central dashboard inside Home Assistant.**

[![Validate MCPHub](https://github.com/HyperCriSiS/Home-Assistant-Apps/actions/workflows/validate-mcphub.yml/badge.svg?branch=main)](https://github.com/HyperCriSiS/Home-Assistant-Apps/actions/workflows/validate-mcphub.yml)
![Architecture amd64](https://img.shields.io/badge/amd64-supported-success)
![Architecture aarch64](https://img.shields.io/badge/aarch64-supported-success)
![Home Assistant](https://img.shields.io/badge/Home%20Assistant-App-41BDF5?logo=homeassistant&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-blue)

MCPHub runs [MCPHub](https://github.com/samanhappy/mcphub) as a Home Assistant App and provides a central control plane for Model Context Protocol servers.

It supports MCPHub Market / Registry discovery, local stdio servers, remote MCP servers, persistent configuration and package caches, Home Assistant Ingress, and an optional OpenAI Secure MCP Tunnel for connecting MCPHub to ChatGPT without exposing MCPHub directly to the public internet.

> [!IMPORTANT]
> Home Assistant Apps require **Home Assistant OS** or a **Supervised** installation. Older Home Assistant versions may still use the term **Add-ons** instead of **Apps**.

## 📦 Installation

### Stable

[![Add stable repository to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FHyperCriSiS%2FHome-Assistant-Apps)

If the button opens the App store without showing the repository dialog, add it manually:

```text
https://github.com/HyperCriSiS/Home-Assistant-Apps
```

Existing users who added the former `Home-Assistant-Addons` repository should keep that repository entry. Do not add both old and new URLs to the same Home Assistant instance: they are treated as separate repository IDs.

Then search for **MCPHub**, install it, start it with the default configuration, and open **Web UI**.

Stable and development-store installations download a prebuilt image for `amd64`
or `aarch64`. Home Assistant does not build the App or install its bundled system
and Python packages on your device. Additional MCP servers launched through `npx`
or `uvx` may still download their own packages on first use.

### Development testing

To test the current `dev-mcphub` candidate before it is promoted to `main`, add the shared generated
development store:

[![Add development repository to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FHyperCriSiS%2FHome-Assistant-Apps%23dev-store)

```text
https://github.com/HyperCriSiS/Home-Assistant-Apps#dev-store
```

The development App is shown as **MCPHub (Dev)** under
**HyperCriSiS Apps (Dev)**, so it can be distinguished from the stable App at a glance.

> [!WARNING]
> Development builds may contain incomplete or breaking changes. Use the stable repository
> for normal production use.

## ✨ Features

- Central MCP server management through MCPHub
- MCPHub Market / Registry discovery
- Local stdio MCP servers
- Remote SSE and Streamable HTTP MCP servers
- Persistent MCPHub configuration
- Persistent npm / npx and uv / uvx package caches
- Home Assistant Ingress dashboard
- Optional managed Home Assistant MCP Server bridge
- Bundled GitHub CLI (`gh`) for `amd64` / `aarch64` with an optional managed GitHub CLI MCP server
- Optional OpenAI Secure MCP Tunnel for ChatGPT / OpenAI clients
- Remote access for Claude, Cursor, VS Code, and other MCP clients through the separate Cloudflared or Tailscale App, with status and an end-to-end address check
- No public MCPHub port required
- No Home Assistant Docker socket access
- No privileged mode
- No host networking
- Supervisor access limited to App info and this App's own options (no control of other Apps)
- Home Assistant hot-backup support (package caches excluded)
- `amd64` and `aarch64` support

## 🏠 MCP access from your home network

MCP clients in your LAN can connect on host port **3001**, enabled by default:
`http://<HA-IP>:3001/mcp` (or `/mcp/<group>`, `/mcp/$smart`) with the header
`Authorization: Bearer <key>`. Create the key in MCPHub under **Keys**.

Port 3001 serves **only MCP endpoints** plus an unauthenticated `/health` check. MCPHub's web interface, login and management API
are not reachable there; they are available exclusively through the Home Assistant sidebar
(Ingress) with your Home Assistant login. Two exceptions are opt-in: the `gateway_access`
level `client_sign_in` adds MCPHub's OAuth endpoints and its sign-in page to this port, and
the separate full access port 3002 (disabled by default) serves the whole MCPHub web interface
and API with MCPHub's own sign-in. Either one makes password sign-in reachable: the built-in
account `admin` still has the password generated on first start, so change it in MCPHub under
Users, or create your own accounts there. See
[DOCS.md](https://github.com/HyperCriSiS/Home-Assistant-Apps/blob/main/MCPHub/DOCS.md#gateway_access).

In Home Assistant, go to **MCPHub → Network** to change the **left-hand host port** if 3001 is occupied. Leave the host-port field empty to turn LAN MCP access off. The connection uses plain HTTP, so only use it on a trusted local network.

See [LAN access instructions](https://github.com/HyperCriSiS/Home-Assistant-Apps/blob/main/MCPHub/LAN_ACCESS.md) for details and security notes.

## 🏡 Home Assistant MCP Server

The App can optionally add Home Assistant's own MCP Server to MCPHub as the
managed server **HomeAssistant MCP (official)** by default. The server name is configurable
through `home_assistant_mcp_server_name` in the App options. The Home Assistant
**MCP Server** integration must already be configured.

Two authentication modes are available:

- **supervisor** — zero-token setup. The App uses the Supervisor-provided Core
  API token and the internal Home Assistant API proxy.
- **restricted_user** — the default and recommended mode when MCP requests
  should run as a dedicated non-admin Home Assistant user. Sign in as that user,
  create a Long-Lived Access Token from the user's profile, and enter the token
  in the App configuration.

The managed server talks only to a loopback proxy inside the MCPHub App.
Home Assistant credentials are injected by that proxy and are never written
into MCPHub's `mcp_settings.json`.

> [!IMPORTANT]
> Supporting the automatic Supervisor mode requires the static
> `homeassistant_api: true` App permission. Selecting `restricted_user`
> changes the credential actually used for MCP requests, but it does not remove
> that static container capability. A truly permission-isolated variant would
> require a separate App package without `homeassistant_api`.

For a dedicated user, the default MCP URL is
`http://homeassistant:8123/api/mcp`. The URL is fully configurable and is not
tied to the Home Assistant Ingress address. You can use a reachable LAN address
or local DNS name, for example `http://192.168.1.20:8123/api/mcp`,
`http://10.0.0.20:8123/api/mcp`, `http://172.20.1.20:8123/api/mcp`, an IPv6
address, or an HTTPS hostname.

The App validates the URL but does not restrict it to a particular private
subnet. For local DNS names, make sure the name resolves from the Home Assistant
App network; mDNS-only names such as `*.local` may not resolve inside every
container environment. Home Assistant may require an administrator token for
MCP APIs other than the built-in Assist API.

## 📡 Tunnel health and controls

Open MCPHub from the Home Assistant sidebar and select **Remote access** in its top bar.
The Ingress-only tunnel dashboard provides **Start**, **Stop**, **Reload** and local
readiness monitoring for the OpenAI tunnel without restarting MCPHub, with local component
diagnostics and bounded redacted live logs. Its **Cloudflare / Tailscale** card shows the state of the
Cloudflared and Tailscale Apps and checks your external address end to end.
LAN port settings remain under Home Assistant App **Network**.

Local process health does not guarantee internet-side connectivity.

## 🌐 Remote access

MCPHub supports two remote-access paths. Both are optional and can be combined.

### ChatGPT through OpenAI Secure MCP Tunnel

The optional tunnel lets ChatGPT reach MCPHub without publishing MCPHub to the internet.

The connection is outbound-only from the App:

```text
ChatGPT
   │
   ▼
OpenAI Secure MCP Tunnel
   ▲
   │ outbound HTTPS
   │
Home Assistant
└── MCPHub
    └── 127.0.0.1:3000
```

No router port forwarding, public reverse proxy, public MCPHub URL, or Cloudflare Tunnel is required for this setup.

Get the **Runtime API Key** from [OpenAI API keys](https://platform.openai.com/settings/organization/api-keys)
(select **Restricted** with **Tunnels: Read + Use**).
Find the separate **Tunnel ID** in [OpenAI Tunnel settings](https://platform.openai.com/settings/organization/tunnels).
It starts with `tunnel_`. Do not use the API key's Tracking ID.

See [DOCS.md](https://github.com/HyperCriSiS/Home-Assistant-Apps/blob/main/MCPHub/DOCS.md) for the complete OpenAI tunnel configuration.

### Claude, Cursor, VS Code and others through Cloudflare or Tailscale

> [!IMPORTANT]
> Breaking change in v2026.10.19: MCPHub no longer bundles `cloudflared` or its own
> Tailscale gateway. Use the separate Cloudflared or Tailscale App instead.

Install the [Cloudflared App](https://my.home-assistant.io/redirect/supervisor_addon/?addon=396f0234_cloudflared&repository_url=https%3A%2F%2Fgithub.com%2Fhomeassistant-apps%2Frepository)
or the [Tailscale App](https://my.home-assistant.io/redirect/supervisor_addon/?addon=a0d7b954_tailscale&repository_url=https%3A%2F%2Fgithub.com%2Fhassio-addons%2Frepository)
and let it forward to MCPHub's MCP-only gateway on port `3001`. Set `external_url` to the
resulting public address, create a bearer key in MCPHub under **Keys**, and use
**Copy client config** in MCPHub to get a ready-made configuration for your client.

For the smallest tool surface, create a focused MCPHub group and use only that group's route:

```text
/mcp/development
/mcp/home
/mcp/web
```

See [DOCS.md](https://github.com/HyperCriSiS/Home-Assistant-Apps/blob/main/MCPHub/DOCS.md) for the Cloudflare and Tailscale setup.

## 🔒 Security model

MCPHub itself binds only to the App container loopback interface.

The fixed `172.30.32.2` allow rule on the Ingress listener is the Home
Assistant-documented Supervisor Ingress source inside the managed App network;
it is not a user-specific LAN address. User LAN addressing is relevant only for
the optional direct Home Assistant MCP URL in `restricted_user` mode.

The dashboard is exposed through a dedicated Home Assistant Ingress adapter. The App does not publish MCPHub directly on the Home Assistant host network.

Home Assistant Ingress provides single sign-on for the dashboard. The Supervisor-provided Home Assistant user identity is mapped into MCPHub only when the request also carries a private per-installation proxy trust secret injected by the local Ingress adapter.

MCP transport authentication remains independent from Home Assistant Ingress. The OpenAI tunnel uses its own route-scoped internal credential; LAN, Cloudflare and Tailscale clients use MCPHub bearer keys through the MCP-only gateway, which never serves the dashboard or management API.

Secrets and MCPHub configuration are stored in the persistent App data directory and are included in Home Assistant hot backups. Re-downloadable package caches are excluded.

MCP servers you add as a command (`npx`, `uvx` or your own executable) run as root inside the App container, as they do in upstream MCPHub. They are not handed the Supervisor token or the MCPHub secrets in their environment, which protects against servers that log or forward it. A server that is malicious on purpose can still read them as root, together with everything stored in the App data directory and under `/ssl`, including saved tokens. Only add servers you trust as much as the App itself.

> [!WARNING]
> Backups can contain MCP server credentials and generated secrets. Treat Home Assistant backups as sensitive data.

## ⚙️ Configuration

The Home Assistant App configuration contains Home Assistant MCP and remote-access options:

| Option | Default | Description |
| --- | --- | --- |
| `home_assistant_mcp_enabled` | `false` | Adds the managed Home Assistant MCP Server to MCPHub |
| `home_assistant_mcp_server_name` | `HomeAssistant MCP (official)` | Unique MCPHub server name; renaming migrates the managed entry |
| `ha_mcp_server_name` | `HomeAssistant MCP (unofficial)` | Unique MCPHub server name of ha-mcp; renaming migrates the managed entry |
| `home_assistant_mcp_auth_mode` | `restricted_user` | Uses either the Supervisor token or a dedicated user token |
| `home_assistant_mcp_user_token` | empty | Dedicated Home Assistant user's Long-Lived Access Token |
| `home_assistant_mcp_url` | `http://homeassistant:8123/api/mcp` | Direct MCP endpoint used by `restricted_user` mode |
| `github_cli_mcp_enabled` | `false` | Adds the bundled GitHub CLI MCP server to MCPHub |
| `github_token` | empty | Optional GitHub token supplied as `GH_TOKEN` to the CLI |
| `tunnel_enabled` | `false` | Enables the OpenAI Secure MCP Tunnel |
| `openai_runtime_api_key` | empty | Runtime API Key used by the tunnel client |
| `tunnel_id` | empty | Tunnel ID (`tunnel_...`) from [OpenAI Tunnel settings](https://platform.openai.com/settings/organization/tunnels); not the API key Tracking ID |
| `tunnel_mcp_path` | `/mcp` | MCPHub route exposed through the tunnel |
| `tunnel_log_level` | `info` | OpenAI tunnel log verbosity |
| `external_url` | empty | Address MCP clients use (for example `https://mcp.example.com`); sets MCPHub's base URL for **Copy client config** and enables the dashboard's address check |
| `gateway_access` | `mcp_only` | What port 3001 serves: `mcp_only` (only `/mcp` with a bearer key) or `client_sign_in` (also MCPHub's OAuth server and sign-in page, so OAuth 2.0 clients such as ChatGPT sign in with an MCPHub user), see [DOCS.md](https://github.com/HyperCriSiS/Home-Assistant-Apps/blob/main/MCPHub/DOCS.md#gateway_access) |

MCP server configuration itself is managed from the MCPHub Web UI. Changing
`home_assistant_mcp_server_name` removes the old managed entry; update any
MCPHub groups or client routes that referred to its previous name.

For detailed configuration, security notes, persistence paths, backups, and troubleshooting, see:

**[Full MCPHub App documentation →](https://github.com/HyperCriSiS/Home-Assistant-Apps/blob/main/MCPHub/DOCS.md)**

## 🏷️ Versioning

MCPHub wrapper releases use calendar versioning:

```text
vYYYY.MM.DD
```

If more than one release is published on the same day, subsequent releases append a
numeric suffix:

```text
v2026.10.05
v2026.10.05.1
v2026.10.05.2
```

Releases up to v2026.12.12-1 used a dash. Home Assistant reads a dash suffix as a prerelease and would not offer it as an update, so the next release converts it.

Development-store builds keep the same release base and add a temporary
`-dev.<build>` suffix.

## 🔄 Updating

Home Assistant detects new App versions from this repository.

Before updating:

1. Review [CHANGELOG.md](https://github.com/HyperCriSiS/Home-Assistant-Apps/blob/main/MCPHub/CHANGELOG.md).
2. Create a Home Assistant backup if the update contains major changes.
3. Update MCPHub from the App page.

## 💬 Support

For issues with this Home Assistant wrapper, open an issue in:

[HyperCriSiS/Home-Assistant-Apps](https://github.com/HyperCriSiS/Home-Assistant-Apps/issues)

For MCPHub application issues, use the upstream project:

[samanhappy/mcphub](https://github.com/samanhappy/mcphub)

For OpenAI Secure MCP Tunnel issues, use:

[openai/tunnel-client](https://github.com/openai/tunnel-client)

## 📄 Licenses

The Home Assistant wrapper is released under the [MIT License](https://github.com/HyperCriSiS/Home-Assistant-Apps/blob/main/MCPHub/LICENSE).

Third-party components retain their own licenses. See [NOTICE.md](https://github.com/HyperCriSiS/Home-Assistant-Apps/blob/main/MCPHub/NOTICE.md) for details.
