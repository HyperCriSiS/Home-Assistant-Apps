"""Regression checks for the LAN MCP gateway on container port 3001."""
import contextlib
import difflib
import importlib.util
import io
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import yaml

ROOT = Path(__file__).resolve().parents[1]
LAN_ROUTE = r"^/mcp(?:/[A-Za-z0-9._$-]+){0,2}$"
STRIPPED_HEADERS = (
    "X-MCPHub-HA-Proxy-Secret", "X-Remote-User-Id",
    "X-Remote-User-Name", "X-Remote-User-Display-Name",
    "X-Remote-User-Email", "X-Remote-User-Groups",
    "X-Forwarded-Prefix", "Proxy-Authorization",
)


LEVELS = ("mcp_only", "client_sign_in")


def load_proxy_module():
    spec = importlib.util.spec_from_file_location(
        "prepare_proxy_config", ROOT / "prepare_proxy_config.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def rendered(level: str = "mcp_only", full_port: bool = False) -> str:
    with contextlib.redirect_stderr(io.StringIO()):
        return load_proxy_module().apply_gateway_access(
            (ROOT / "ingress.conf").read_text(), level, full_port)


def lan_block(level: str = "mcp_only") -> str:
    return rendered(level).split("server {\n    listen 3001;", 1)[1]


def locations(block: str) -> list[str]:
    return ["location " + part for part in block.split("    location ")[1:]]


class LanAccessTests(unittest.TestCase):
    def test_lan_mcp_port_enabled_by_default(self):
        config = yaml.safe_load((ROOT / "config.yaml").read_text())
        self.assertEqual(config["ports"]["3001/tcp"], 3001)
        description = config["ports_description"]["3001/tcp"]
        self.assertIn("default port 3001", description)
        self.assertIn("only /mcp", description)
        self.assertIn("Leave blank", description)
        self.assertTrue(config["ingress"])
        self.assertTrue(config["panel_admin"])
        self.assertFalse(config.get("host_network", False))

    def test_lan_serves_only_mcp_routes(self):
        lan = lan_block()
        self.assertIn(f'location ~ "{LAN_ROUTE}" {{', lan)
        # Forward the normalized URI so raw dot-segment paths never reach MCPHub.
        self.assertIn("proxy_pass http://127.0.0.1:3000$uri$is_args$args;", lan)
        self.assertIn("location = /health {", lan)
        self.assertIn("location / {\n        return 404;\n    }", lan)
        # Exactly two upstream proxies: health and the MCP route.
        self.assertEqual(lan.count("proxy_pass "), 2)

    def test_lan_route_pattern_accepts_mcp_and_rejects_management(self):
        route = re.compile(LAN_ROUTE)
        for path in ("/mcp", "/mcp/home", "/mcp/$smart", "/mcp/$smart/home"):
            with self.subTest(path=path):
                self.assertTrue(route.fullmatch(path))
        for path in ("/", "/api/servers", "/api/better-auth/user", "/login",
                     "/sse", "/messages", "/mcpx", "/mcp/a/b/c", "/mcp/",
                     "/_mcphub_tunnels/", "/mcp/a b"):
            with self.subTest(path=path):
                self.assertFalse(route.fullmatch(path))

    def test_lan_proxy_has_no_ingress_privilege(self):
        ingress = rendered().split("server {\n    listen 3001;", 1)[0]
        lan = lan_block()
        self.assertIn("allow 172.30.32.2;", ingress)
        self.assertIn("__HA_INGRESS_PROXY_SECRET__", ingress)
        self.assertNotIn("__HA_INGRESS_PROXY_SECRET__", lan)
        for header in STRIPPED_HEADERS:
            self.assertIn(f'proxy_set_header {header} "";', lan)
        # The client's own MCPHub bearer key passes through unchanged.
        self.assertNotIn("proxy_set_header Authorization \"Bearer", lan)

    def test_native_auth_remains_enabled(self):
        prepare = (ROOT / "prepare_config.py").read_text()
        self.assertIn('routing["skipAuth"] = False', prepare)
        self.assertIn('routing["enableBearerAuth"] = True', prepare)

    def test_hot_backup_skips_package_caches(self):
        config = yaml.safe_load((ROOT / "config.yaml").read_text())
        self.assertEqual(config["backup"], "hot")
        self.assertIn("cache/*", config["backup_exclude"])
        self.assertIn("home/.npm/*", config["backup_exclude"])

    def test_gateway_is_the_only_remote_origin(self):
        # Cloudflared and Tailscale Apps forward to port 3001; the App no longer
        # renders separate Cloudflare or Tailscale origins with their own keys.
        proxy = (ROOT / "prepare_proxy_config.py").read_text()
        template = (ROOT / "ingress.conf").read_text()
        self.assertNotIn("127.0.0.1:3000", proxy)
        for gone in ("8098", "__CLOUDFLARE_SERVER_BLOCK__", "__TAILSCALE_SERVER_BLOCK__"):
            self.assertNotIn(gone, template)
            self.assertNotIn(gone, proxy)
        # Port 3002 is the full access port now and closed unless the user maps it.
        self.assertNotIn("listen 3002", rendered())
        config = yaml.safe_load((ROOT / "config.yaml").read_text())
        self.assertEqual(config["ports"], {"3001/tcp": 3001, "3002/tcp": None})

    def test_gateway_marks_its_responses_for_the_address_check(self):
        self.assertIn('add_header X-MCPHub-Gateway "mcp-only" always;', lan_block())


class ClientSignInTests(unittest.TestCase):
    def oauth_locations(self) -> list[str]:
        added = lan_block("client_sign_in").split("# Level client_sign_in:", 1)[1]
        return locations(added.split("    # Web interface, login,", 1)[0])

    def test_mcp_only_by_default_and_optional_for_existing_installations(self):
        config = yaml.safe_load((ROOT / "config.yaml").read_text())
        self.assertEqual(config["options"]["remote_access"]["gateway_access"], "mcp_only")
        # Required keys added to a group would invalidate options saved earlier.
        self.assertEqual(config["schema"]["remote_access"]["gateway_access"],
                         "list(mcp_only|client_sign_in)?")

    def test_unset_and_unknown_levels_fail_closed_to_mcp_only(self):
        for value in ("", None, "bogus", "full", "client_sign_in ", "CLIENT_SIGN_IN"):
            with self.subTest(value=value):
                self.assertEqual(rendered(value), rendered())

    def test_mcp_only_gateway_has_no_oauth_or_login_route(self):
        off = rendered()
        for gone in ("__GATEWAY_", "oauth", "/login", "/api/auth", "/assets",
                     "/public-config", "limit_req", "log_format"):
            self.assertNotIn(gone, off)
        self.assertEqual(lan_block().count("    location "), 3)

    def test_client_sign_in_only_adds_to_the_default_configuration(self):
        on, off = rendered("client_sign_in"), rendered()
        self.assertNotIn("__GATEWAY_", on)
        removed = [line for line in difflib.ndiff(off.splitlines(), on.splitlines())
                   if line.startswith("- ")]
        self.assertEqual(removed, [])
        self.assertTrue(on.startswith(
            "# Login rate limit from MCPHub's Nginx guide "
            "(docs/configuration/nginx.mdx).\n"
            "limit_req_zone $binary_remote_addr zone=login:10m rate=1r/s;\n"))

    def test_client_sign_in_logs_its_404_without_query_or_referrer(self):
        on = rendered("client_sign_in")
        log_format = on.split("log_format mcphub_gateway_404 ", 1)[1].split(";", 1)[0]
        for secret in ("$request ", "$request_uri", "$args", "$http_referer"):
            self.assertNotIn(secret, log_format)
        self.assertTrue(on.endswith(
            "    location / {\n"
            "        access_log /dev/stdout mcphub_gateway_404;\n"
            "        return 404;\n    }\n}\n"))

    def test_oauth_routes_strip_ingress_identity_and_stay_out_of_the_log(self):
        locations = self.oauth_locations()
        self.assertEqual(len(locations), 2)
        for location in locations:
            with self.subTest(location=location.splitlines()[0]):
                for header in STRIPPED_HEADERS:
                    self.assertIn(f'proxy_set_header {header} "";', location)
                self.assertIn("access_log off;", location)
                self.assertIn("proxy_pass http://127.0.0.1:3000$uri$is_args$args;", location)
                self.assertIn("proxy_set_header X-Forwarded-For $remote_addr;", location)
                self.assertIn("proxy_set_header X-Forwarded-Proto $scheme;", location)
                self.assertNotIn("__HA_INGRESS_PROXY_SECRET__", location)

    def test_login_is_rate_limited_as_in_the_upstream_guide(self):
        login, routes = self.oauth_locations()
        self.assertTrue(login.startswith('location ~ "^/api/auth/(?:login|passkey/options|passkey/login)$" {'))
        self.assertIn("limit_req zone=login burst=5;", login)
        self.assertNotIn("limit_req", routes)

    def test_sign_in_pattern_serves_only_password_and_passkey_login(self):
        login, _ = self.oauth_locations()
        route = re.compile(re.match(r'location ~ "(.+)" \{', login).group(1))
        for path in ("/api/auth/login", "/api/auth/passkey/options", "/api/auth/passkey/login"):
            with self.subTest(path=path):
                self.assertTrue(route.fullmatch(path))
        for path in ("/api/auth/passkeys", "/api/auth/passkeys/register/options",
                     "/api/auth/passkeys/register", "/api/auth/passkey", "/api/auth/register",
                     "/api/auth/passkey/options/x", "/x/api/auth/login"):
            with self.subTest(path=path):
                self.assertIsNone(route.fullmatch(path))

    def test_route_pattern_serves_only_the_oauth_flow(self):
        _, routes = self.oauth_locations()
        route = re.compile(re.match(r'location ~ "(.+)" \{', routes).group(1))
        for path in (
            "/.well-known/oauth-authorization-server",
            "/.well-known/oauth-protected-resource",
            "/.well-known/oauth-protected-resource/mcp",
            "/.well-known/oauth-protected-resource/mcp/home",
            "/.well-known/oauth-protected-resource/mcp/$smart",
            "/.well-known/oauth-protected-resource/mcp/$smart/home",
            "/oauth/register", "/oauth/authorize", "/oauth/token", "/oauth/userinfo",
            "/login", "/public-config", "/api/auth/user", "/assets/index-CI8-5_Sr.js",
        ):
            with self.subTest(path=path):
                self.assertTrue(route.fullmatch(path))
        for path in (
            "/", "/config", "/api/settings", "/api/users", "/api/servers",
            "/api/auth/register", "/api/auth/change-password", "/api/auth/user/x",
            "/api/better-auth/user", "/oauth/clients", "/oauth/callback",
            "/oauth/register/client-id", "/oauth/approvals", "/login/x", "/users",
            "/assets/", "/assets/a/b", "/assets/../api/users", "/mcphub-ha-nav.js",
            "/.well-known/mcp-marketplace",
            "/.well-known/oauth-protected-resource/sse",
            "/.well-known/oauth-protected-resource/api/users",
            "/.well-known/oauth-protected-resource/mcp/a/b/c",
            "/_mcphub_tunnels/",
        ):
            with self.subTest(path=path):
                self.assertFalse(route.fullmatch(path))


class FullAccessPortTests(unittest.TestCase):
    def full_block(self, level: str = "mcp_only") -> str:
        return rendered(level, True).split("server {\n    listen 3002;", 1)[1]

    def test_port_is_disabled_by_default(self):
        config = yaml.safe_load((ROOT / "config.yaml").read_text())
        self.assertEqual(config["ports"], {"3001/tcp": 3001, "3002/tcp": None})
        description = config["ports_description"]["3002/tcp"]
        self.assertIn("Disabled by default", description)
        self.assertIn("admin", description)

    def test_unmapped_port_renders_no_server(self):
        for level in LEVELS:
            with self.subTest(level=level):
                self.assertEqual(rendered(level, False), rendered(level))
                for gone in ("3002", "__GATEWAY_", "full_login", "mcphub_gateway_full"):
                    self.assertNotIn(gone, rendered(level))
        # Only a real True opens the port.
        for value in (None, 0, "", "true", 1, 3002):
            with self.subTest(value=value):
                self.assertEqual(rendered("mcp_only", value), rendered())

    def test_mapped_port_only_adds_to_either_level(self):
        for level in LEVELS:
            with self.subTest(level=level):
                on, off = rendered(level, True), rendered(level)
                self.assertNotIn("__GATEWAY_", on)
                removed = [line for line in difflib.ndiff(off.splitlines(), on.splitlines())
                           if line.startswith("- ")]
                self.assertEqual(removed, [])
                # Port 3001 keeps its own routes and its catch-all 404.
                self.assertEqual(
                    lan_block(level), on.split("server {\n    listen 3001;", 1)[1].split(
                        "\n# Full access:", 1)[0])
                # One rate limit zone per name, or Nginx refuses to start.
                zones = re.findall(r"^limit_req_zone .* zone=(\w+):", on, re.M)
                self.assertEqual(len(zones), len(set(zones)))
                self.assertIn("full_login", zones)

    def test_full_port_proxies_everything_except_the_tunnel_console(self):
        full = self.full_block()
        login, sign_in, console, everything = locations(full)
        self.assertTrue(console.startswith(
            "location ^~ /_mcphub_tunnels/ {\n        return 404;\n    }"))
        self.assertTrue(everything.startswith("location / {"))
        self.assertTrue(full.endswith("        proxy_send_timeout 3600s;\n    }\n}\n"))
        self.assertNotIn("8093", full)
        for location in (login, sign_in, everything):
            self.assertIn("        proxy_pass http://127.0.0.1:3000;\n", location)
        for directive in ("proxy_set_header Upgrade $http_upgrade;",
                          'proxy_set_header Connection "upgrade";',
                          "proxy_buffering off;", "proxy_request_buffering off;",
                          "proxy_read_timeout 3600s;", "proxy_send_timeout 3600s;"):
            self.assertIn(directive, everything)

    def test_full_port_has_no_ingress_privilege(self):
        full = self.full_block()
        self.assertNotIn("__HA_INGRESS_PROXY_SECRET__", full)
        self.assertNotIn("$http_x_remote_user", full)
        login, sign_in, _, everything = locations(full)
        for location in (login, sign_in, everything):
            with self.subTest(location=location.splitlines()[0]):
                for header in STRIPPED_HEADERS:
                    self.assertIn(f'proxy_set_header {header} "";', location)
                self.assertIn("proxy_set_header X-Forwarded-For $remote_addr;", location)

    def test_full_port_rate_limits_login_and_keeps_secrets_out_of_the_log(self):
        login, sign_in, _, everything = locations(self.full_block())
        self.assertIn("limit_req zone=full_login burst=5;", login)
        self.assertIn("access_log off;", login)
        self.assertIn("access_log off;", sign_in)
        self.assertNotIn("access_log", everything)
        login_route = re.compile(re.match(r'location ~\* "(.+)" \{', login).group(1), re.I)
        sign_in_route = re.compile(re.match(r'location ~\* "(.+)" \{', sign_in).group(1), re.I)
        # Express ignores letter case and a trailing slash, so Nginx must too.
        for path in ("/api/auth/login", "/api/auth/login/", "/API/Auth/Login",
                     "/api/auth/passkey/options", "/api/auth/passkey/login/"):
            self.assertTrue(login_route.search(path), path)
        for path in ("/api/auth/loginx", "/api/auth/user", "/x/api/auth/login",
                     "/api/auth/passkeys", "/api/auth/passkeys/register"):
            self.assertFalse(login_route.search(path), path)
        for path in ("/oauth/authorize", "/oauth/token", "/OAuth/token", "/login", "/login/"):
            self.assertTrue(sign_in_route.search(path), path)
        for path in ("/", "/loginx", "/api/servers", "/x/oauth/token"):
            self.assertFalse(sign_in_route.search(path), path)
        # Everything else is logged without query string and referrer.
        self.assertIn("    access_log /dev/stdout mcphub_gateway_full;\n", self.full_block())
        log_format = rendered("mcp_only", True).split(
            "log_format mcphub_gateway_full ", 1)[1].split(";", 1)[0]
        for secret in ("$request ", "$request_uri", "$args", "$http_referer"):
            self.assertNotIn(secret, log_format)


class SupervisorPortMappingTests(unittest.TestCase):
    def mapped(self, body=None, error=None, token="test") -> bool:
        module = load_proxy_module()
        opener = MagicMock()
        if error is not None:
            opener.open.side_effect = error
        else:
            opener.open.return_value.__enter__.return_value = io.StringIO(json.dumps(body))
        with patch.dict(module.os.environ, {"SUPERVISOR_TOKEN": token}), \
                patch.object(module, "build_opener", return_value=opener), \
                contextlib.redirect_stderr(io.StringIO()):
            result = module.full_access_port_mapped()
        if token:
            request = opener.open.call_args.args[0]
            self.assertEqual(request.full_url, "http://supervisor/addons/self/info")
        else:
            opener.open.assert_not_called()
        return result

    def test_mapped_host_port_opens_the_full_access_port(self):
        network = {"3001/tcp": 3001, "3002/tcp": 3002}
        self.assertIs(self.mapped({"result": "ok", "data": {"network": network}}), True)
        network["3002/tcp"] = 8443
        self.assertIs(self.mapped({"result": "ok", "data": {"network": network}}), True)

    def test_unmapped_or_unreadable_mapping_stays_closed(self):
        for data in ({"network": {"3001/tcp": 3001, "3002/tcp": None}},
                     {"network": {"3001/tcp": 3001}}, {"network": None}, {},
                     {"network": {"3002/tcp": "3002"}}, {"network": {"3002/tcp": True}},
                     {"network": {"3002/tcp": 0}}):
            with self.subTest(data=data):
                self.assertIs(self.mapped({"result": "ok", "data": data}), False)
        for body in ([], "text", {"result": "error"}):
            with self.subTest(body=body):
                self.assertIs(self.mapped(body), False)

    def test_failing_supervisor_call_stays_closed(self):
        for error in (OSError("unreachable"), TimeoutError(), ValueError("no JSON")):
            with self.subTest(error=error):
                self.assertIs(self.mapped(error=error), False)
        self.assertIs(self.mapped({"data": {"network": {"3002/tcp": 3002}}}, token=""), False)


class StartupNoticeTests(unittest.TestCase):
    def run_main(self, remote_access: dict, full_port: bool = False) -> tuple[str, str]:
        module = load_proxy_module()
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            (base / "options.json").write_text(json.dumps({"remote_access": remote_access}))
            (base / "secret").write_text("ci-proxy-secret")
            stderr = io.StringIO()
            with patch.object(module, "OPTIONS_FILE", base / "options.json"), \
                    patch.object(module, "TEMPLATE_FILE", ROOT / "ingress.conf"), \
                    patch.object(module, "OUTPUT_FILE", base / "mcphub.conf"), \
                    patch.object(module, "HA_INGRESS_PROXY_SECRET_FILE", base / "secret"), \
                    patch.object(module, "full_access_port_mapped", return_value=full_port), \
                    contextlib.redirect_stderr(stderr):
                module.main()
            config = (base / "mcphub.conf").read_text()
        self.assertNotIn("__GATEWAY_", config)
        return stderr.getvalue(), config

    def test_default_starts_without_a_notice_and_without_port_3002(self):
        for remote_access in ({}, {"gateway_access": "mcp_only"}):
            log, config = self.run_main(remote_access)
            self.assertEqual(log, "")
            self.assertNotIn("listen 3002;", config)
            self.assertNotIn("limit_req", config)

    def test_sign_in_and_full_port_print_the_admin_notice_once(self):
        url = "https://mcp.example.com"
        for remote_access, full_port, ports in (
            ({"gateway_access": "client_sign_in", "external_url": url}, False, "Port 3001 now accepts"),
            ({"external_url": url}, True, "Port 3002 now accepts"),
            ({}, True, "Port 3002 now accepts"),
            ({"gateway_access": "client_sign_in", "external_url": url}, True,
             "Ports 3001 and 3002 now accept"),
        ):
            with self.subTest(remote_access=remote_access, full_port=full_port):
                log, config = self.run_main(remote_access, full_port)
                self.assertEqual(log.count("\n"), 1)
                self.assertIn(f"[WARN] {ports} MCPHub sign-ins. The built-in "
                              "account admin still has the password generated", log)
                self.assertEqual("listen 3002;" in config, full_port)

    def test_client_sign_in_without_external_url_warns(self):
        log, _ = self.run_main({"gateway_access": "client_sign_in"})
        self.assertIn("gateway_access is client_sign_in without external_url", log)

    def test_unknown_level_warns_and_stays_closed(self):
        for level in ("everything", "full"):
            log, config = self.run_main({"gateway_access": level})
            self.assertIn(f"Unknown gateway_access {level!r}; using mcp_only", log)
            self.assertNotIn("sign-ins", log)
            self.assertNotIn("oauth", config)


if __name__ == "__main__":
    unittest.main()
