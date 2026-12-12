"""Regression checks for the LAN MCP gateway on container port 3001."""
import difflib
import importlib.util
from pathlib import Path
import re
import unittest
import yaml

ROOT = Path(__file__).resolve().parents[1]
LAN_ROUTE = r"^/mcp(?:/[A-Za-z0-9._$-]+){0,2}$"
STRIPPED_HEADERS = (
    "X-MCPHub-HA-Proxy-Secret", "X-Remote-User-Id",
    "X-Remote-User-Name", "X-Remote-User-Display-Name",
    "X-Remote-User-Email", "X-Remote-User-Groups",
    "X-Forwarded-Prefix", "Proxy-Authorization",
)


def rendered(native_oauth: bool = False) -> str:
    spec = importlib.util.spec_from_file_location(
        "prepare_proxy_config", ROOT / "prepare_proxy_config.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.apply_native_oauth((ROOT / "ingress.conf").read_text(), native_oauth)


def lan_block(native_oauth: bool = False) -> str:
    return rendered(native_oauth).split("server {\n    listen 3001;", 1)[1]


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
        for gone in ("8098", "listen 3002", "__CLOUDFLARE_SERVER_BLOCK__",
                     "__TAILSCALE_SERVER_BLOCK__"):
            self.assertNotIn(gone, template)
            self.assertNotIn(gone, proxy)
        config = yaml.safe_load((ROOT / "config.yaml").read_text())
        self.assertEqual(list(config["ports"]), ["3001/tcp"])

    def test_gateway_marks_its_responses_for_the_address_check(self):
        self.assertIn('add_header X-MCPHub-Gateway "mcp-only" always;', lan_block())


class NativeOAuthTests(unittest.TestCase):
    def oauth_locations(self) -> list[str]:
        added = lan_block(True).split("# Option native_oauth:", 1)[1]
        added = added.split("    # Web interface, login,", 1)[0]
        return ["location " + part for part in added.split("    location ")[1:]]

    def test_disabled_by_default_and_optional_for_existing_installations(self):
        config = yaml.safe_load((ROOT / "config.yaml").read_text())
        self.assertIs(config["options"]["remote_access"]["native_oauth"], False)
        # Required keys added to a group would invalidate options saved earlier.
        self.assertEqual(config["schema"]["remote_access"]["native_oauth"], "bool?")

    def test_disabled_gateway_has_no_oauth_or_login_route(self):
        off = rendered()
        for gone in ("NATIVE_OAUTH", "oauth", "/login", "/api/auth", "/assets",
                     "/public-config", "limit_req", "log_format"):
            self.assertNotIn(gone, off)
        self.assertEqual(lan_block().count("    location "), 3)

    def test_enabled_gateway_only_adds_to_the_default_configuration(self):
        on, off = rendered(True), rendered()
        self.assertNotIn("NATIVE_OAUTH", on)
        removed = [line for line in difflib.ndiff(off.splitlines(), on.splitlines())
                   if line.startswith("- ")]
        self.assertEqual(removed, [])
        self.assertTrue(on.startswith(
            "# Login rate limit from MCPHub's Nginx guide "
            "(docs/configuration/nginx.mdx).\n"
            "limit_req_zone $binary_remote_addr zone=login:10m rate=1r/s;\n"))

    def test_enabled_gateway_logs_its_404_without_query_or_referrer(self):
        on = rendered(True)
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
        self.assertTrue(login.startswith("location = /api/auth/login {"))
        self.assertIn("limit_req zone=login burst=5;", login)
        self.assertNotIn("limit_req", routes)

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


if __name__ == "__main__":
    unittest.main()
