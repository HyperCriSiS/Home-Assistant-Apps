# MCPHub gateway access levels: roadmap

The MCPHub App exposes two doors to MCPHub's internal Express server (port 3000):

- **Ingress (8099):** the Home Assistant sidebar. Home Assistant signs the user in,
  nginx forwards the `X-Remote-User-*` headers plus a private proxy secret, and the
  App's auth patch turns them into an admin session. Unchanged by this roadmap.
- **Gateway (3001):** for LAN, tunnels and MCP clients. Today it serves only
  `/mcp` with a bearer key, plus `/health`. The dev-only `native_oauth` option adds
  a curated list of OAuth and login routes.

Every upstream feature with its own routes (OAuth, webhooks, the admin MCP endpoint)
is blocked on 3001 until the App adds it. This roadmap replaces the single
`native_oauth` switch with one access level that also allows MCPHub's full,
upstream-like behavior.

## Goal

One option, `remote_access.gateway_access`, with three levels:

| Level | Value | Port 3001 serves |
| --- | --- | --- |
| 1 | `mcp_only` (default) | `/mcp` routes with a bearer key and `/health`. Exactly today's gateway. |
| 2 | `client_sign_in` | Level 1 plus MCPHub's OAuth server and the login page it needs, so MCP clients connect without a bearer key. Exactly today's `native_oauth` routes. |
| 3 | `full` | Everything MCPHub serves, like a native upstream install: dashboard, API, OAuth and every future route. |

Rules that hold on every level:

- The gateway always clears `X-MCPHub-HA-Proxy-Secret` and every `X-Remote-User-*`
  header, so a gateway request is never a Home Assistant session.
- The tunnel console (`/_mcphub_tunnels/`, port 8093) stays Ingress-only.
- `limit_req zone=login` on `/api/auth/login`, from upstream's nginx guide.
- Requests that can carry passwords, codes or tokens stay out of the access log.
- The App never changes MCPHub accounts. The built-in `admin` account keeps the
  password upstream generated on first start. Accounts are managed in MCPHub's own
  user management, reached through Ingress.

## Admin account notice

Ingress users never sign in as `admin`, so most users do not know the account exists.
Levels 2 and 3 make password sign-in reachable on 3001. The notice below appears in
the option description, in DOCS.md and once in the log at startup when the level is
2 or 3:

> Port 3001 now accepts MCPHub sign-ins. The built-in account `admin` still has the
> password generated on first start. Change it in MCPHub under Users, or create your
> own accounts there.

The log line never contains a password.

## Level 2 growth rule

A new upstream route joins level 2 only when all three hold:

1. MCP clients need it to sign in, connect or use tools; it is not administration.
2. It does not grant admin rights over 3001 (servers, settings, users, groups, keys).
3. It is a closed set of paths that the integration test can cover.

Candidates from MCPHub's next release: the JWT bearer grant (ID-JAG) and the
credential header prefix. Administration features (admin MCP endpoint, webhooks,
user groups) stay level 3. The release agent flags candidates when it reads upstream
release notes; the owner decides.

## Implementation plan

1. **Option.** In `MCPHub/config.yaml` replace `native_oauth: false` /
   `native_oauth: bool?` with `gateway_access: mcp_only` /
   `gateway_access: list(mcp_only|client_sign_in|full)?`. An unset value means
   `mcp_only`. `native_oauth` was never on main, so there is no migration; dev
   testers pick level 2 again (changelog says so).
2. **Template.** In `MCPHub/ingress.conf` keep the current `__NATIVE_OAUTH_*__`
   block as the level 2 block, renamed to `__GATEWAY_SIGN_IN_*__`. Add a
   `__GATEWAY_FULL_*__` block: a `location /` that proxies to
   `http://127.0.0.1:3000` with the same header clearing as `/mcp`, WebSocket
   upgrade, no buffering and long timeouts, plus `access_log off` for
   `/api/auth/login`, `/oauth/` and `/login`. The existing catch-all `return 404`
   lives in a `__GATEWAY_RESTRICTED_*__` block that is removed on level 3.
3. **Renderer.** In `MCPHub/prepare_proxy_config.py` replace
   `apply_native_oauth(template, enabled)` with
   `apply_gateway_access(template, level)`, which keeps or strips the marked blocks.
   Unknown values fail closed to `mcp_only` with a warning. Keep the existing
   warning when level 2 or 3 runs without `external_url`, and print the admin
   notice on level 2 and 3.
4. **Texts.** `MCPHub/translations/en.yaml` and `de.yaml`: option name, a
   description that explains the three levels, the base URL rule ("the address your
   MCP clients use: the LAN address at home, the public https address from the
   internet; not needed for the OpenAI tunnel") and the admin notice. Keep lines
   within yamllint's limit.
5. **Docs.** `MCPHub/DOCS.md`, `README.md` and `LAN_ACCESS.md`: replace the
   native OAuth section with the three levels, the admin notice and the advice to
   use one MCPHub user per client and to set group visibility, since groups without
   visibility are open to every signed-in user.
6. **Tests.** `MCPHub/tests/test_lan_access.py` and
   `test_grouped_configuration.py`: rendering for each level, unknown value, level 1
   identical to the current gateway, header clearing present in every gateway
   location, tunnel console absent from 3001. `.github/scripts/integration-test-mcphub.sh`
   and `.github/workflows/validate-mcphub.yml`: run the gateway checks for all three
   levels. Level 3 checks: dashboard reachable on 3001, forged `X-Remote-User-*`
   and proxy secret headers do not create a session, `/_mcphub_tunnels/` is 404,
   login rate limit answers 503, no password or token in the log.
7. **Release.** Bump `MCPHub/config.yaml` version and add a changelog entry under
   the new version, as `docs/engineering/APP-STANDARDS.md` describes. The change
   lands on `dev-mcphub` and reaches `main` only after the owner removes `hold`
   from the release pull request.

## Later

- Extend level 2 with client-facing upstream features under the growth rule.
- Revisit whether level 2 is still needed once upstream ships its own route
  scoping for reverse proxies.
