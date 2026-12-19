# MCPHub gateway access levels: roadmap

The MCPHub App exposes three doors to MCPHub's internal Express server (port 3000):

- **Ingress (8099):** the Home Assistant sidebar. Home Assistant signs the user in,
  nginx forwards the `X-Remote-User-*` headers plus a private proxy secret, and the
  App's auth patch turns them into an admin session. Unchanged by this roadmap.
- **Gateway (3001):** for LAN, tunnels and MCP clients. It serves `/mcp` with a
  bearer key, plus `/health`, and on request the routes MCP clients need to sign in.
- **Full access (3002):** everything MCPHub serves, like a native upstream install,
  with MCPHub's own sign-in. Disabled by default.

Every upstream feature with its own routes (OAuth, webhooks, the admin MCP endpoint)
is blocked on 3001 until the App adds it. This roadmap replaces the dev-only
`native_oauth` switch with an access level for port 3001 and adds the full access
port for MCPHub's upstream-like behavior.

## Goal

Port 3001 has one option, `remote_access.gateway_access`, with two levels:

| Level | Value | Port 3001 serves |
| --- | --- | --- |
| 1 | `mcp_only` (default) | `/mcp` routes with a bearer key and `/health`. Exactly the gateway before this roadmap. |
| 2 | `client_sign_in` | Level 1 plus MCPHub's OAuth server and the login page it needs, so MCP clients connect without a bearer key. Exactly the former `native_oauth` routes. |

Port 3002 has no option. It is listed under `ports` as `3002/tcp: null`, and the
user enables it by entering a host port in the App's Network section. It serves the
dashboard, the API, OAuth and every future route.

Rules that hold on both ports:

- Every proxied request has `X-MCPHub-HA-Proxy-Secret` and every `X-Remote-User-*`
  header cleared, so a request to 3001 or 3002 is never a Home Assistant session.
- The tunnel console (`/_mcphub_tunnels/`, port 8093) stays Ingress-only.
- A login rate limit on `/api/auth/login` and the passkey sign-in routes, from upstream's nginx guide.
- Requests that can carry passwords, codes or tokens stay out of the access log.
- The App never changes MCPHub accounts. The built-in `admin` account keeps the
  password upstream generated on first start. Accounts are managed in MCPHub's own
  user management, reached through Ingress.

Rule for port 3002 only:

- Its nginx server is rendered only while the port is mapped, because other
  containers on the Supervisor network reach container ports even when they are
  unmapped. The App reads the mapping from `http://supervisor/addons/self/info`
  (`data.network["3002/tcp"]`) at start and keeps the port closed when the value is
  null or the call fails.

## Admin account notice

Ingress users never sign in as `admin`, so most users do not know the account exists.
Level 2 and port 3002 make password sign-in reachable. The notice below appears in
the option and port descriptions, in DOCS.md and once in the log at startup when
level 2 is active or port 3002 is enabled, naming the affected port or ports:

> Port 3001 now accepts MCPHub sign-ins. The built-in account `admin` still has the
> password generated on first start. Change it in MCPHub under Users, or create your
> own accounts there.

The log line never contains a password.

## Level 2 growth rule

A new upstream route joins level 2 only when all three hold:

1. MCP clients need it to sign in, connect or use tools; it is not administration.
2. It does not grant admin rights over 3001 (servers, settings, users, groups, keys).
3. It is a closed set of paths that the integration test can cover.

Until a feature joins level 2 it is only available through the full access port.
The option description and DOCS.md say so.

Candidates from MCPHub's next release: the JWT bearer grant (ID-JAG) and the
credential header prefix. Administration features (admin MCP endpoint, webhooks,
user groups) stay on the full access port. The release agent flags candidates when
it reads upstream release notes; the owner decides.

## Implementation plan

1. **Option and port.** In `MCPHub/config.yaml` replace `native_oauth: false` /
   `native_oauth: bool?` with `gateway_access: mcp_only` /
   `gateway_access: list(mcp_only|client_sign_in)?`. An unset value means
   `mcp_only`. `native_oauth` shipped on main in v2026.12.12-1, so
   `prepare_config.py` migrates an enabled `native_oauth` to `client_sign_in`
   at the first start. Add `3002/tcp: null` to `ports`
   with a `ports_description`; the description of 3001 stays as it is.
2. **Template.** In `MCPHub/ingress.conf` keep the former `__NATIVE_OAUTH_*__`
   block as the level 2 block, renamed to `__GATEWAY_SIGN_IN_*__`. Add a
   `__GATEWAY_FULL_*__` block with a separate `server { listen 3002; }`: a
   `location /` that proxies to `http://127.0.0.1:3000` with the same header
   clearing as `/mcp`, WebSocket upgrade, no buffering and long timeouts, a rate
   limited `/api/auth/login`, `access_log off` for `/api/auth/login`, `/oauth/` and
   `/login`, and a 404 for `/_mcphub_tunnels/`. The server of port 3001 keeps its
   catch-all `return 404` on both levels.
3. **Renderer.** In `MCPHub/prepare_proxy_config.py` replace
   `apply_native_oauth(template, enabled)` with
   `apply_gateway_access(template, level, full_port)`, which keeps or strips the
   marked blocks. Unknown levels fail closed to `mcp_only` with a warning.
   `full_access_port_mapped()` asks the Supervisor and fails closed. Keep the
   existing warning when level 2 runs without `external_url`, and print the admin
   notice when level 2 is active or port 3002 is enabled.
4. **Texts.** `MCPHub/translations/en.yaml` and `de.yaml`: option name, a
   description that explains the two levels and that level 2 is extended over
   time, the base URL rule ("the address your MCP clients use: the LAN address at
   home, the public https address from the internet; not needed for the OpenAI
   tunnel"), the admin notice and the description of port 3002. Keep lines within
   yamllint's limit.
5. **Docs.** `MCPHub/DOCS.md`, `README.md` and `LAN_ACCESS.md`: replace the
   native OAuth section with the two levels, the full access port, the admin
   notice and the advice to use one MCPHub user per client and to set group
   visibility, since groups without visibility are open to every signed-in user.
6. **Tests.** `MCPHub/tests/test_lan_access.py` and
   `test_grouped_configuration.py`: rendering for each level with port 3002 mapped
   and unmapped, unknown value, level 1 identical to the former gateway, a failing
   Supervisor call, header clearing in every proxied location of 3001 and 3002,
   tunnel console absent from both. `.github/scripts/integration-test-mcphub.sh`
   and `.github/workflows/validate-mcphub.yml`: run the gateway checks for both
   levels and, with a stand-in Supervisor, for port 3002: closed while unmapped,
   dashboard reachable when mapped, forged `X-Remote-User-*` and proxy secret
   headers do not create a session, `/_mcphub_tunnels/` is 404, login rate limit
   answers 503, no password or token in the log.
7. **Release.** Bump `MCPHub/config.yaml` version and add a changelog entry under
   the new version, as `docs/engineering/APP-STANDARDS.md` describes. The change
   lands on `dev-mcphub` and reaches `main` only after the owner removes `hold`
   from the release pull request.

## Later

- Extend level 2 with client-facing upstream features under the growth rule.
  Done so far: passkey sign-in (`/api/auth/passkey/options`, `/api/auth/passkey/login`).
- Revisit whether level 2 is still needed once upstream ships its own route
  scoping for reverse proxies.
