# MCPHub documentation

## ℹ️ About

This add-on runs MCPHub as a central control plane for MCP servers inside Home Assistant.

MCPHub can discover, configure, start, stop, group, monitor, and route multiple MCP
servers while exposing them through stable MCP endpoints.

A managed Home Assistant MCP bridge is also available. It can connect MCPHub
back to Home Assistant's own MCP Server without storing the Home Assistant
credential in MCPHub.

MCP clients reach MCPHub in these ways:

- **LAN:** the MCP-only gateway on port 3001, with an MCPHub bearer key
- **OpenAI Secure MCP Tunnel** for ChatGPT and supported OpenAI clients, built in
- **Cloudflare or Tailscale** for Claude, Cursor, VS Code, and other remote MCP
  clients, through the separate Cloudflared or Tailscale App, which forward to
  the same MCP-only gateway

All remote access is optional; the methods can be combined.

## 📦 Installation

Add this repository to the Home Assistant App store:

`https://github.com/HyperCriSiS/Home-Assistant-Apps`

Install **MCPHub** and start it with the default configuration first. Remote access is
disabled by default so the dashboard can be verified independently.

The stable and generated development stores use the public multi-architecture
image `ghcr.io/hypercrisis/mcphub`. Supervisor downloads the tag matching the App
version and selects `amd64` or `aarch64` automatically. System packages, the GitHub
CLI and its Python MCP environment are installed in CI before publication.
Additional `npx` / `uvx` MCP servers can still install packages locally on first use;
their caches persist across restarts.

## 🚀 First start

1. Start **MCPHub**.
2. Open **Web UI** from the Home Assistant App page.
3. Use MCPHub's **Market**, **Registry**, or **Add Server** flow to configure MCP servers.
4. Create focused groups for the tools each external client actually needs.
5. Verify that the selected servers connect successfully.
6. Enable remote access only after MCPHub is working locally.

No additional MCPHub dashboard login is required. Home Assistant Ingress authenticates
the Home Assistant user. Supervisor-provided `X-Remote-User-Id`,
`X-Remote-User-Name`, and `X-Remote-User-Display-Name` headers are then mapped
into MCPHub's request user context.

The App accepts those identity headers only when the trusted local Ingress adapter also
supplies a private per-installation proxy secret. Remote tunnel traffic cannot set or
reuse this trust marker.

The Home Assistant panel is configured with `panel_admin: true`. Because only
Home Assistant administrators are intended to enter this Ingress panel, trusted Ingress
identities are mapped to MCPHub administrators. The CI metadata checks enforce that
`panel_admin` remains enabled while this mapping is in use.

## 🎛️ Limit which tools a client receives

MCPHub groups are the preferred way to avoid exposing every MCP server and tool to every
client.

Examples:

- `/mcp/development`
- `/mcp/home`
- `/mcp/web`

A client connected to a group endpoint only discovers tools from servers in that group.

Both OpenAI and Cloudflare have their own route option, so they can expose different
groups at the same time.

Smart Routing is also supported by MCPHub through `/mcp/$smart`, but it requires
additional PostgreSQL/pgvector and embedding-service setup. This Home Assistant wrapper
does not automatically enable that extra infrastructure.

## 🧰 Unofficial Home Assistant MCP (ha-mcp)

Enable `ha_mcp_enabled` to run the community server
[ha-mcp](https://homeassistant-ai.github.io/ha-mcp/) inside this App. MCPHub
lists it as `HomeAssistant MCP (unofficial)`, next to the official server.

- The App starts the ha-mcp release pinned in its image over Streamable HTTP on
  `127.0.0.1:8096`. It is never published; clients reach it only through MCPHub.
- ha-mcp updates arrive with App updates. A restart never installs a newer
  release on its own.
- `ha_mcp_auth_mode` `supervisor` needs no token. `restricted_user` uses
  `ha_mcp_user_token` and `ha_mcp_url`; ha-mcp has fewer features without
  administrator rights.
- ha-mcp can change your Home Assistant configuration. `/mcp` includes it, also
  for the OpenAI tunnel, so use MCPHub groups and limited keys for clients that
  should not have it.
- Do not also connect a separate ha-mcp installation to the same clients.

### Full Supervisor rights with the ha-mcp App

`ha_mcp_auth_mode: supervisor` is a system admin in Home Assistant, not a Supervisor
user: it cannot manage Apps or the App store or read their logs. The
[ha-mcp App](https://github.com/homeassistant-ai/ha-mcp) has these rights, and this
App intentionally does not. To use it:

1. Install it from its own repository, start it and copy the secret path from its log
   line `MCP Server URL`.
2. Turn off `ha_mcp_enabled` in this App.
3. In MCPHub, add a Streamable HTTP server with the URL
   `http://homeassistant:9583/private_...`, using your secret path.

Everyone with access to this server can manage your Apps, so limit it with MCPHub
groups and keys. The URL contains a secret; treat it like a password.

## 🏡 Home Assistant MCP Server

The wrapper registers its managed MCPHub server under
`home_assistant_mcp_server_name` (default: `HomeAssistant MCP (official)`; the old default `ha-home-assistant` is renamed to it automatically). When enabled,
MCPHub connects to a loopback-only Nginx
bridge on `127.0.0.1:8097`; that bridge forwards Streamable HTTP requests to
Home Assistant and injects the selected Home Assistant credential.

The Home Assistant **MCP Server** integration must already be configured. The
wrapper intentionally does not create Home Assistant users, authentication
entries, or config entries through undocumented internal APIs.

### Authentication mode: `restricted_user` (default)

Use this mode when MCP requests should run as a dedicated Home Assistant user.

1. Create a dedicated **non-admin** Home Assistant user.
2. Sign in as that user in a separate/private browser session.
3. Open that user's profile and create a Long-Lived Access Token.
4. Enable `home_assistant_mcp_enabled`.
5. Set `home_assistant_mcp_auth_mode` to `restricted_user`.
6. Paste the token into `home_assistant_mcp_user_token`.
7. Keep `home_assistant_mcp_url` at its default unless the internal Home
   Assistant HTTP endpoint differs.

The default URL is:

```text
http://homeassistant:8123/api/mcp
```

The direct URL is not tied to any particular LAN subnet. Any Home Assistant MCP
endpoint reachable from the App network can be used, including addresses in
`192.168.0.0/16`, `10.0.0.0/8`, `172.16.0.0/12`, IPv6, or a resolvable
local DNS hostname. Non-default ports and HTTPS are supported. For HTTPS
hostnames the proxy enables SNI and **verifies the certificate and hostname**.
Ordinary LAN HTTP works without a certificate and is unchanged. For an HTTPS
endpoint with a private CA, place a PEM CA file in Home Assistant's SSL share,
for example `/ssl/home-assistant-ca.pem`, and set `home_assistant_mcp_ca_file`
to that path. The SSL share is mounted read-only. Untrusted or hostname-mismatched
HTTPS certificates are rejected without an insecure fallback. A malformed CA
file disables only the managed Home Assistant MCP bridge, not MCPHub or Ingress.

Prefer a normal LAN IP or DNS name that resolves from containers. An mDNS-only
`*.local` hostname is not guaranteed to resolve in every Home Assistant App
network.

Home Assistant's built-in Assist MCP API can be used by non-admin users.
Other MCP APIs may require an administrator token depending on the API exposed
by the Home Assistant MCP Server integration.

### Authentication mode: `supervisor`

This mode requires no manually created user token. The wrapper forwards to:

```text
http://supervisor/core/api/mcp
```

and injects the `SUPERVISOR_TOKEN` supplied by Home Assistant.

> [!IMPORTANT]
> The `homeassistant_api: true` permission required for Supervisor mode is an
> App-manifest capability and cannot be toggled dynamically from App options.
> Therefore `restricted_user` controls the credential used by the managed MCP
> bridge but does not revoke the container's static Home Assistant API
> capability. True container-level least privilege would require a separate
> MCPHub App variant without that permission.

### Managed-server behavior

- The default MCPHub server name is `HomeAssistant MCP (official)`; configure a distinct name
  with `home_assistant_mcp_server_name` using 1-64 letters, digits, dots,
  underscores, or hyphens, beginning with a letter or digit.
- Renaming or disabling removes the previous managed entry, including entries
  created by older versions of the App. Existing MCPHub groups or routes
  referencing the old name must be updated manually after a rename.
- Name conflicts with existing user-created servers are rejected rather than
  overwriting those servers.
- The Home Assistant token is injected by the local proxy and is not written to
  `mcp_settings.json`.
- The local bridge listens only on `127.0.0.1:8097`.

## 🚇 OpenAI Secure MCP Tunnel

### `tunnel_enabled`

Default: `false`

Enables the OpenAI Secure MCP Tunnel.

### `openai_runtime_api_key`

OpenAI Runtime API Key used by the Secure MCP Tunnel client. Create it in
[OpenAI Runtime API keys](https://platform.openai.com/settings/organization/api-keys) with **Restricted** access and
**Tunnels: Read + Use**. Do not use an Admin API key for the tunnel daemon.

### `tunnel_id`

The OpenAI Secure MCP Tunnel ID. Find it in
[OpenAI Tunnel settings](https://platform.openai.com/settings/organization/tunnels). It starts with `tunnel_`
(for example `tunnel_0123456789abcdef0123456789abcdef`).
It is separate from the Runtime API Key. **Do not use the API key Tracking ID.**

### `tunnel_mcp_path`

Default: `/mcp`

Selects the MCPHub route exposed to OpenAI.

Examples:

- `/mcp`
- `/mcp/development`
- `/mcp/$smart`
- `/mcp/$smart/development`

### `tunnel_log_level`

Default: `info`

Allowed values are `debug`, `info`, and `warn`.

Raw HTTP logging remains disabled so Authorization headers are not intentionally written
to the App log.

### Live tunnel controls and automatic recovery

The OpenAI tunnel is supervised by a tunnel controller that runs separately
from MCPHub. Open MCPHub from the Home Assistant sidebar and
select **Remote access** in its top bar. The tunnel dashboard provides **Start**,
**Stop**, and **Reload** without restarting MCPHub itself. Access is restricted
to the Home Assistant Ingress adapter.

- The App option `tunnel_enabled` is the permission gate: a disabled tunnel never starts, and **Start** reports an error.
- On first start the tunnel runs automatically if its option is enabled.
- **Start** and **Stop** are remembered across App restarts and updates
  (stored as `0600` files in `/data/secrets`). After **Stop**, the tunnel stays
  stopped until you press **Start** again, even if the option remains enabled.
- **Reload** rereads the current App options, including the Runtime API Key,
  without exposing the credentials to the page.
- Redacted output of `tunnel-client` appears in the Home Assistant App log
  (prefixed `[openai-tunnel]`) and under **Show logs** on the dashboard.
- The manager checks `/healthz` and `/readyz` every five seconds. A running
  but temporarily unready client is allowed to recover on its own. If its
  process exits, its liveness fails for one minute, or its readiness stays
  unavailable for ten minutes, it retries after exponential backoff (maximum
  five minutes). An invalid/missing credential suspends retries until an
  operator corrects the configuration and presses **Reload**.
- Tunnel failure or restart does not stop MCPHub's Ingress dashboard or local
  MCP servers. OpenAI connection availability is distinct from MCPHub health.
- Changes to the MCP path may require an App restart to regenerate MCPHub's
  own bearer-key scope; live reload only changes the tunnel client itself.

The tunnel controller binds `127.0.0.1:8093`. The OpenAI client's native health
listener is `127.0.0.1:8080`. Neither address is exposed through the Home
Assistant host or the MCP gateway. The control page and JSON API
contain no API keys, Tunnel IDs, or user tokens.

## 🌐 Remote access through the Cloudflared and Tailscale Apps

> **Breaking change in v2026.10.19:** MCPHub no longer bundles `cloudflared` or
> its own Tailscale gateway. The options `cloudflare_tunnel_enabled`,
> `cloudflare_tunnel_token`, `cloudflare_mcp_path`, `tailscale_funnel_enabled`,
> `tailscale_mcp_path` and `tailscale_funnel_url`, host port `3002`, and the
> generated Cloudflare and Tailscale client keys are removed. Remote clients
> now use a normal MCPHub bearer key.

Cloudflare and Tailscale run in their own Home Assistant Apps, which already
manage connectors, updates and logs. They forward to MCPHub's MCP-only gateway
on port `3001` (see [LAN access](https://github.com/HyperCriSiS/Home-Assistant-Apps/blob/main/MCPHub/LAN_ACCESS.md)). By default the gateway accepts only
`/mcp` routes, MCPHub checks the bearer key, and the web interface, login and
management API are not reachable through it. [`gateway_access`](#gateway_access)
adds client sign-in, and the separate [full access port](#full-access-port-3002)
serves the whole of MCPHub.

- [Cloudflared App](https://my.home-assistant.io/redirect/supervisor_addon/?addon=396f0234_cloudflared&repository_url=https%3A%2F%2Fgithub.com%2Fhomeassistant-apps%2Frepository)
- [Tailscale App](https://my.home-assistant.io/redirect/supervisor_addon/?addon=a0d7b954_tailscale&repository_url=https%3A%2F%2Fgithub.com%2Fhassio-addons%2Frepository)

### `external_url`

Optional. The address your MCP clients use, without a path, for example
`https://mcp.example.com` or `http://192.168.1.10:3001`.

- MCPHub uses it as its base URL, so **Copy client config** on a server or group
  card produces configurations that work from outside Home Assistant. While the
  option is set it overrides the base URL in MCPHub's own settings; when you
  clear it, a base URL set manually in MCPHub is kept.
- The tunnel dashboard's **Check external address** sends one request to
  `<external_url>/mcp` without credentials and without following redirects.
  Only a `401` that carries the gateway's `X-MCPHub-Gateway` marker counts as
  reachable, which proves the full path through Cloudflare or Funnel.

### `gateway_access`

What the gateway on port `3001` serves:

| Value | Port `3001` serves |
| --- | --- |
| `mcp_only` (default) | `/mcp` routes with a bearer key and `/health`. |
| `client_sign_in` | The same, plus MCPHub's OAuth server and the sign-in page it needs. |

With `client_sign_in`, MCP clients that support OAuth 2.0 (for example
ChatGPT) can connect to `<external_url>/mcp/...` without a bearer key: the
client registers itself, you sign in with an MCPHub user and approve the
access, and MCPHub issues the tokens. Bearer keys keep working.

> Port 3001 now accepts MCPHub sign-ins. The built-in account `admin` still has
> the password generated on first start. Change it in MCPHub under Users, or
> create your own accounts there.

The App prints the same notice to its log at every start while the level is
active. The App never changes MCPHub accounts; you manage them in MCPHub under
**Users**, reached through the Home Assistant sidebar.

`client_sign_in` is extended over time. A new MCPHub feature joins the level
after a review, and only when all three hold:

1. MCP clients need it to sign in, connect or use tools; it is not
   administration.
2. It does not grant admin rights over port `3001` (servers, settings, users,
   groups, keys).
3. It is a closed set of paths that the App's integration test can cover.

Until then such a feature is only available through the
[full access port](#full-access-port-3002).

With `client_sign_in` the gateway additionally serves only these paths; the
dashboard, the management API and everything else still return 404:

| Path | Purpose |
| --- | --- |
| `/.well-known/oauth-authorization-server` | Authorization server metadata |
| `/.well-known/oauth-protected-resource`, `/.well-known/oauth-protected-resource/mcp[/...]` | Protected resource metadata for every MCP route the gateway serves |
| `/oauth/register`, `/oauth/authorize`, `/oauth/token`, `/oauth/userinfo` | Client registration, sign-in approval, tokens |
| `/login`, `/assets/<file>`, `/public-config` | MCPHub's sign-in page |
| `/api/auth/login`, `/api/auth/user` | Sign-in with user name and password |
| `/api/auth/passkey/options`, `/api/auth/passkey/login` | Sign-in with a passkey |

Requirements:

- Set `external_url` to the public `https://` address of the gateway. MCPHub
  builds the issuer and all endpoint URLs in its OAuth metadata from it, and
  tokens are bound to `<external_url>/mcp/...`. Without it MCPHub falls back to
  the host name of each request and `http://`, which remote clients reject.
  The App log shows a warning in that case.
- The OAuth server and dynamic client registration are enabled in MCPHub's
  settings. Both are MCPHub defaults, but MCPHub 1.3.10 refuses client
  registration (HTTP 403) until its settings were saved once: open the
  settings in MCPHub, check the OAuth server section and save it.

Security notes:

- **MCPHub's sign-in page becomes reachable by everyone who can reach port
  `3001`**, including through Cloudflare or Tailscale Funnel. Use long, unique
  passwords for every MCPHub user. This includes the built-in `admin` user:
  MCPHub generates its password on the first start and prints it once to the
  App log. Change it under **Users** before selecting this level.
- Create **one non-admin MCPHub user per connected service** and sign in with
  that user when the service asks for access. Administrators see every server
  and group, so do not approve a client with an admin user.
- Give **every group a visibility** (private, selected users or public). A
  group without a visibility setting, as created by older MCPHub versions, is
  open to every signed-in user.
- Sign-in attempts are limited to one per second per client address (burst of
  five) by the gateway, in addition to MCPHub's own limit of 20 attempts in 15
  minutes. Both count the address that connects to port `3001`. Behind the
  Cloudflared or Tailscale App that is the App's address, so all remote
  visitors share one limit. Forwarded client addresses are not trusted because
  any LAN client could forge them.
- MCPHub's sign-in page passes its session token in the address of the
  `/oauth/authorize` request. The gateway therefore does not write requests to
  the paths above to the App log and logs its 404 answers without query string
  and referrer. A tunnel provider in front of the gateway may still record
  that address.
- Passkeys are bound to the exact host name of the page they were registered
  on. Only a passkey registered under the host name of `external_url` is
  offered here. Passkeys registered through Home Assistant Ingress or through
  the [full access port](#full-access-port-3002) under a LAN address do not
  work on this sign-in page, and browsers refuse passkeys on plain `http://`
  addresses other than `localhost`. Registering one for this host name
  therefore requires serving MCPHub's full interface under that name while
  you add it, for example by pointing the host name at port `3002` for that
  moment, which exposes the whole interface as long as it lasts. Adding,
  listing and removing passkeys is not available through port `3001`.
  Passkey sign-in shares the password sign-in limit.
- Social sign-in and self-registration are not available through the gateway.

### Full access port `3002`

Disabled by default. It serves everything MCPHub serves, like a native MCPHub
installation: the dashboard, the management API, the OAuth server and every
future MCPHub route, protected by MCPHub's own sign-in instead of your Home
Assistant login. Only the tunnel dashboard stays exclusive to the Home
Assistant sidebar.

To enable it, open **MCPHub → Network**, enter a host port such as `3002` for
`3002/tcp`, save and restart the App. Clear the field to disable it again. The
App asks the Supervisor at every start whether the port is mapped and serves
it only then; if that request fails, the port stays closed.

> Port 3002 now accepts MCPHub sign-ins. The built-in account `admin` still has
> the password generated on first start. Change it in MCPHub under Users, or
> create your own accounts there.

The App prints the same notice to its log at every start while the port is
enabled.

- The port uses plain HTTP and is reachable from your LAN only, unless you
  forward it. Everyone who can reach it can try to sign in, and an MCPHub
  administrator who signs in there controls every server, key and user. Do
  not forward it to the internet without an additional protection such as
  Cloudflare Access or a Tailscale network.
- Use one MCPHub user per client and give every group a visibility, as
  described for `client_sign_in` above: a group without a visibility setting
  is open to every signed-in user.
- A request to this port is never a Home Assistant session: the App removes
  all Home Assistant identity headers, exactly as on port `3001`.
- Password and passkey sign-in attempts are limited to one per second per
  client address (burst of five). Sign-in requests, `/oauth/...` and `/login`
  are not written to the App log, and all other requests are logged without query
  string and referrer.

### Cloudflare

With the Cloudflared App's **local tunnel** (it manages `external_hostname`),
add MCPHub under `additional_hosts` in that App's configuration:

```yaml
additional_hosts:
  - hostname: mcp.example.com
    service: http://<Home Assistant IP>:3001
```

With a **remote-managed tunnel** (`tunnel_token`), `additional_hosts` is
ignored; create the same public hostname and service in the Cloudflare
dashboard instead. The tunnel dashboard shows this entry with your Home
Assistant address and the published host port filled in.

Then set `external_url` to `https://mcp.example.com`, create a bearer key in
MCPHub under **Keys**, and use **Copy client config** in MCPHub.

### Tailscale

Devices in your tailnet reach MCPHub directly at
`http://<Home Assistant Tailscale name>:3001/mcp`. Tailscale encrypts this
traffic, so the plain `http://` address is fine inside the tailnet.

For public access through **Funnel**, the Tailscale App's own options only share
Home Assistant itself. Configure Funnel for MCPHub once with the Tailscale CLI
inside the Tailscale App container, for example from the Advanced SSH & Web
Terminal App with protection mode disabled:

```bash
docker exec addon_a0d7b954_tailscale /opt/tailscale funnel --bg --https=8443 http://127.0.0.1:3001
docker exec addon_a0d7b954_tailscale /opt/tailscale funnel status
```

- `--bg` stores the setting in Tailscale's state, so it survives restarts and
  updates of the Tailscale App. This is not an officially supported option of
  that App; check `funnel status` after major Tailscale App updates.
- Port `8443` avoids a conflict when `share_homeassistant` already uses `443`.
- Funnel must be allowed for the node in your tailnet policy.
- Set `external_url` to `https://<node>.<tailnet>.ts.net:8443`.

### Tunnel dashboard

Open MCPHub from the Home Assistant sidebar and select **Remote access** in its top bar.
The dashboard is a separate page served only through authenticated Home Assistant
Ingress; **Open MCPHub** returns to the MCPHub interface. It has two cards:

- **OpenAI Secure Tunnel** with status, **Start**, **Stop**, **Reload**,
  diagnostics and logs.
- **Remote access** with the external address and its check, the published MCP
  gateway address, and the state and version of the Cloudflared and Tailscale
  Apps with links to open or install them. It reads App state through
  read-only Supervisor info calls and never starts, stops or reconfigures the
  other Apps.

The App adds only this one link to MCPHub's top bar. The link is rendered solely
inside a Home Assistant Ingress session; the MCP gateway never serves the
MCPHub interface. Home Assistant's App configuration page cannot show buttons or
session-specific Ingress links, so its sections point to the **Remote access** button.

## 🏗️ Dashboard and local proxy architecture

MCPHub is patched to bind to `127.0.0.1:3000` inside the App container.

Nginx provides these adapters:

- `8099` — Home Assistant Ingress, reachable only from the Supervisor Ingress gateway
- `3001` — MCP-only gateway for LAN clients and the Cloudflared and Tailscale
  Apps: only `/mcp` routes with an MCPHub bearer key, no web interface or
  management API
- `127.0.0.1:8097` — optional bridge to Home Assistant's own MCP Server

MCPHub dashboard authentication is not globally disabled. Instead, authenticated Home
Assistant Ingress requests carry the Home Assistant user identity plus a private
per-installation trust marker generated by the App.

The MCP gateway explicitly removes all Home Assistant identity and trust headers
before proxying to MCPHub. A remote client or misconfigured tunnel can therefore
never impersonate a Home Assistant user or reach the MCPHub dashboard or API.
The optional [full access port](#full-access-port-3002) removes the same headers;
there the dashboard and API require an MCPHub sign-in.

## 🔑 Authentication model

Home Assistant dashboard access and remote MCP transport use separate authentication
paths:

- Home Assistant Ingress uses the authenticated Home Assistant user identity plus a
  private local proxy trust secret.
- OpenAI Secure MCP Tunnel uses its own internal MCPHub bearer key, automatically
  scoped to the configured MCP route whenever possible.
- LAN, Cloudflare and Tailscale clients use MCPHub bearer keys you create under
  **Keys**; MCPHub can limit each key to specific servers or groups.
- With `gateway_access` set to `client_sign_in`, the same clients can instead
  sign in with an MCPHub user through OAuth 2.0 and get that user's access.
- The optional full access port `3002` uses MCPHub's own user sign-in.

Home Assistant Ingress does not reuse any of these credentials. When upgrading from
an older version, the App removes the system keys of the former built-in Cloudflare
and Tailscale origins so they no longer grant access.

## 💾 Persistence

MCPHub configuration is stored below:

`/data/mcphub/`

Imported Skills, servers installed from MCPB packages and MCPHub's other
working files are stored below `/data/mcphub/app-data/`, which the App links to
MCPHub's `data` directory.

Generated runtime secrets are stored below:

`/data/secrets/`

Package caches are persisted for dynamically launched MCP servers:

- npm / npx: `/data/cache/npm`
- uv / uvx: `/data/cache/uv`

## ➕ Adding MCP servers

The standard MCPHub image includes Node.js, Python, npm/pnpm, uv/uvx, Git, and build
tools. Many stdio MCP servers can therefore be installed and launched directly by MCPHub.

Remote SSE and Streamable HTTP MCP servers can be configured by URL. OpenAPI endpoints
can also be wrapped by MCPHub where appropriate.

### GitHub MCP

GitHub is intentionally not hard-coded into this Home Assistant App.

Search MCPHub's Market or Registry for the GitHub MCP implementation you want to use,
review its current upstream authentication instructions, and configure the required
credential in MCPHub.

### Trilium Notes

The [Trilium Notes App](https://github.com/HyperCriSiS/Home-Assistant-Apps/blob/main/TriliumNext%20Notes/README.md#-ai-and-mcp-server) (Trilium v0.107.0 or later) has a built-in MCP server. MCPHub reaches it over the internal Home Assistant network, so Trilium's host port stays closed and only MCPHub stores the Trilium token.

1. In Trilium, enable the MCP server under **Options → AI / LLM** and create a token under **Options → ETAPI**.
2. Open MCPHub as a Home Assistant administrator and add a server:
   - Type: Streamable HTTP
   - URL: `http://83d84113-trilium:8080/mcp` (see the Trilium README for other hostnames)
   - Header `Authorization` with the value `Bearer <token>`
3. Save. MCPHub lists the Trilium tools, prefixed with the server name.

MCPHub refuses server URLs that resolve to private addresses unless an administrator owns the server. A server added by a Home Assistant user without administrator rights fails with `resolves to blocked address`.

The Trilium tools can change and delete notes. Put the server in its own group or limit the keys of clients that should not have it.

## 🐙 Optional GitHub CLI MCP

The App can manage an additional universal GitHub CLI MCP server without requiring a
custom Docker image. It is disabled by default.

### `github_cli_mcp_enabled`

Default: `false`

When enabled, the App registers the managed `ha-github-cli` stdio server in MCPHub.
The App image already bundles GitHub CLI (`gh` version `2.101.0`) for `amd64` and
`aarch64`. The release archive is downloaded and SHA-256 verified during the
Docker image build, not when the MCP server starts.

The `gh-cli-mcp-server==0.3.0` package and its pinned `mcp==1.30.0` Python SDK
are also installed at image-build time in `/opt/gh-cli-mcp/`. The helper launches
the preinstalled MCP server directly, without `uvx` resolution or runtime
package downloads.

Only the GitHub CLI configuration is persisted in `/data/tools/github-cli/config/`.
The `gh` binary and MCP server environment are part of the App image and are
updated with the image, rather than stored in `/data`.

### `github_token`

Optional GitHub Personal Access Token used as `GH_TOKEN` by GitHub CLI. Authenticated
access is required for private repositories and write operations. The App writes this
value to `/data/secrets/github_token` with mode `0600`; it is not copied into
`mcp_settings.json`.

If the integration is enabled without a token, the server still starts, but GitHub CLI
is limited to operations that work without authentication.

Disabling the option removes only the App-managed `ha-github-cli` entry. GitHub MCP
servers created manually under other names are not modified.

## 🐳 Docker-based MCP servers

This App intentionally does not expose the Home Assistant Docker socket and does not run
in privileged mode.

MCP servers that strictly require launching their own Docker containers are therefore
not supported through host Docker access in this version.

## 🗄️ Backups

The App uses Home Assistant hot backups, so MCPHub and its tunnels keep running while
a backup is created. The persistent `/data` directory contains the MCPHub configuration
and generated secrets required to restore the instance. Re-downloadable npm and uv
package caches below `/data/cache` and `/data/home/.npm` and temporary file uploads
below `/data/mcphub/app-data/uploads/staging` are excluded from backups.

Treat backups as sensitive because they may contain MCP server credentials and tunnel
configuration.

## 🩺 Troubleshooting

### MCPHub exits during startup

Check the App log for the first MCPHub error. Configuration parsing and upstream package
failures normally appear before the wrapper reports that MCPHub exited.

### The Web UI does not open

Check that MCPHub reached the ready state and that Nginx started afterward.

The MCPHub interface is available only through Home Assistant; use **Open Web UI** or
the sidebar entry. Port 3001 is an MCP-only gateway and returns 404 for the interface.

### A remote client cannot connect

Open the tunnel dashboard and select **Check external address**:

- **Reaches MCPHub:** the path works; check the client's bearer key and URL path.
- **Not reachable:** check the Cloudflared or Tailscale App and its log, and that
  host port `3001` is published under **MCPHub → Network**.
- **Answers, but not MCPHub:** the hostname forwards somewhere else, for example
  to Home Assistant on port `8123` instead of `3001`.
- **Redirected:** often a Cloudflare Access login or an `http://` to `https://`
  redirect; use the final `https://` address as `external_url`.

### The remote client receives 401

Create or copy a valid key in MCPHub under **Keys** and send it as
`Authorization: Bearer <key>`. Keys limited to certain servers or groups only work
for those routes.

### The remote client receives 404

The MCP gateway serves only `/mcp`, `/mcp/<group-or-server>` and
`/mcp/$smart[/<group>]`. Every other path, including the MCPHub interface,
returns 404. OAuth clients additionally need the paths listed under
[`gateway_access`](https://github.com/HyperCriSiS/Home-Assistant-Apps/blob/main/MCPHub/DOCS.md#gateway_access).

### A server fails to start

Open the server entry in MCPHub and inspect its logs.

For stdio servers, verify the package name, executable, environment variables, and
network access.

### The OpenAI tunnel does not start

Verify that:

- `tunnel_enabled` is enabled
- the OpenAI Runtime API Key is present
- the Tunnel ID is correct
- the selected `tunnel_mcp_path` exists
- MCPHub itself is healthy

## 🧪 Development changelog and stable promotion

The development store builds MCPHub from `dev-mcphub` and assigns an
independently increasing `-dev.N` version. Its generated changelog starts with
the exact `-dev.N` version and lists all relevant commits and changed files
since the current Stable release on `main`. Every Dev revision has its own
entry, stored in `.dev-store-mcphub-changes.json` and retained on future builds.
The first entry establishes a tracking baseline; earlier changes still appear
in the full Stable comparison. The curated source `MCPHub/CHANGELOG.md` is
preserved beneath these entries. MCPHub-specific CI and automation changes
also create MCPHub Dev revisions, but Trilium-only changes do not.

When merging user-visible App changes into `dev-mcphub`, update the current
changelog entry with the actual new features, fixes, security changes, and any
migration caveats. The upstream-update script records the upstream image bump;
it cannot describe unrelated App wrapper changes made between upstream releases.

Before promoting MCPHub to `main`, the Stable candidate must include the full
Git history and all changed files since the current `main` release, in addition
to its human-written feature and fix notes. Generate the audit section with:

```sh
python3 .github/scripts/generate-mcphub-changelog.py stable
```

The `Validate MCPHub` workflow rejects promotion PRs into `main` when the
complete section is missing or outdated. The updated promotion workflow uses
a separate `release/mcphub-candidate` branch with full notes, preparing a PR
**for manual merge only**. It never merges or releases automatically.
GitHub executes `workflow_run` workflows from the default branch; therefore
this improved promotion workflow starts operating after it first reaches `main`.
For the **first** Stable promotion after this change, prepare the candidate
manually using the command above and review the result before merging.
Do not merge a direct PR from `dev-mcphub` without the required audit section.
Keep the existing release history intact.
