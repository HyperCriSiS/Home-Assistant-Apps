#!/usr/bin/env python3
"""Web UI for Proton Mail Bridge, served through Home Assistant Ingress.

Bridge runs with its gRPC frontend (`bridge --grpc`), the interface Proton's own
desktop app uses. This process starts Bridge, keeps its event stream open and
translates a small JSON API for the page into gRPC calls. Only the Ingress
proxy and the container itself may connect.
"""
import base64
import json
import os
import re
import signal
import socket
import subprocess
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import grpc
from google.protobuf import empty_pb2, wrappers_pb2

import bridge_pb2
import bridge_pb2_grpc

UI_PORT = 8099
ALLOWED_CLIENTS = {"172.30.32.2", "127.0.0.1"}  # Ingress proxy, container itself
IMAP_PORT, SMTP_PORT = 9143, 9025  # forwarded by socat in run.sh
BRIDGE = ["/usr/local/bin/bridge", "--grpc", "--no-window"]
SERVER_CONFIG = Path.home() / ".config/protonmail/bridge-v3/grpcServerConfig.json"
PAGE = Path(__file__).with_name("index.html")
EMPTY = empty_pb2.Empty()
LOGIN_TIMEOUT = 600  # seconds the Proton password is kept for an unfinished sign-in

LOGIN_ERRORS = {
    "USERNAME_PASSWORD_ERROR": "Incorrect email address or password.",
    "FREE_USER": "Bridge needs a paid Proton plan.",
    "CONNECTION_ERROR": "Proton could not be reached. Check the internet connection.",
    "TFA_ERROR": "Incorrect two-factor code. Try again.",
    "TFA_ABORT": "Sign-in canceled after too many wrong codes.",
    "TWO_PASSWORDS_ERROR": "Incorrect mailbox password. Try again.",
    "TWO_PASSWORDS_ABORT": "Sign-in canceled after too many wrong mailbox passwords.",
    "HV_ERROR": "The human verification failed. Sign in again.",
    "FIDO_PIN_INVALID": "Security keys are not supported here. Use your authenticator app code.",
    "FIDO_PIN_BLOCKED": "Security keys are not supported here. Use your authenticator app code.",
    "FIDO_ERROR": "Security keys are not supported here. Use your authenticator app code.",
}
# Errors after which the current step can be retried; all others end the sign-in.
RETRY_STEP = {"TFA_ERROR": "2fa", "TWO_PASSWORDS_ERROR": "two_passwords"}


def supervisor(path):
    request = urllib.request.Request(
        f"http://supervisor{path}", headers={"Authorization": f"Bearer {os.environ.get('SUPERVISOR_TOKEN', '')}"})
    with urllib.request.urlopen(request, timeout=5) as response:
        return json.load(response)["data"]


_network = {"time": 0.0, "value": None}


def network():
    """Address and host ports mail clients in the local network use; None where
    unknown or closed. Host ports only change with an App restart, so the
    answer is kept for five minutes."""
    if _network["value"] is None or time.monotonic() - _network["time"] > 300:
        try:
            ports = supervisor("/addons/self/info").get("network") or {}
            interfaces = sorted(supervisor("/network/info").get("interfaces", []),
                                key=lambda interface: not interface.get("primary"))
            addresses = [address.split("/")[0] for interface in interfaces
                         for address in (interface.get("ipv4") or {}).get("address") or []]
            value = {"host": addresses[0] if addresses else None,
                     "imap_port": ports.get(f"{IMAP_PORT}/tcp"), "smtp_port": ports.get(f"{SMTP_PORT}/tcp")}
        except (OSError, ValueError, KeyError, AttributeError):
            value = {"host": None, "imap_port": None, "smtp_port": None}
        _network.update(time=time.monotonic(), value=value)
    return _network["value"]


def encode(secret):
    """Bridge expects passwords and codes base64 encoded."""
    return base64.b64encode(secret.encode("utf-8"))


class State:
    """What the page shows, kept current by Bridge's event stream."""

    def __init__(self):
        self.lock = threading.Lock()
        self.internet = None
        self.sync = {}
        self.notices = []
        self.login_password = None
        self.reset_login()

    def reset_login(self, error=""):
        self.login = {"step": "idle", "username": "", "error": error, "hv_url": ""}
        self.login_password = None

    def expire_login(self, login):
        """Forget the Proton password of a sign-in that was left unfinished."""
        with self.lock:
            if self.login is login and self.login_password is not None:
                self.reset_login("The sign-in timed out. Start it again.")

    def notice(self, text):
        self.notices = (self.notices + [{"time": int(time.time()), "text": text}])[-10:]

    def apply(self, event):
        """Fold one StreamEvent into the state."""
        with self.lock:
            group = event.WhichOneof("event")
            if group is None:
                return
            inner = getattr(event, group)
            if group == "genericError":  # the only group without an inner oneof
                self.on_genericError(None, inner)
                return
            kind = inner.WhichOneof("event")
            if kind is None:
                return
            handler = getattr(self, f"on_{group}", None)
            if handler:
                handler(kind, getattr(inner, kind))

    def on_app(self, kind, data):
        if kind == "internetStatus":
            self.internet = data.connected
        elif kind == "userNotification":
            self.notice(" ".join(part for part in (data.title, data.subtitle, data.body) if part))

    def on_login(self, kind, data):
        if kind in ("tfaRequested", "tfaOrFidoRequested"):
            self.login.update(step="2fa", error="")
        elif kind == "twoPasswordRequested":
            self.login.update(step="two_passwords", error="")
        elif kind == "hvRequested":
            self.login.update(step="hv", hv_url=data.hvUrl, error="")
        elif kind == "fidoRequested":
            self.reset_login(
                "This account only allows a security key, which Bridge cannot use without its desktop "
                "app. Add an authenticator app to the account and sign in again."
            )
        elif kind in ("finished", "alreadyLoggedIn"):
            self.reset_login()
        elif kind == "error":
            name = bridge_pb2.LoginErrorType.Name(data.type)
            # Bridge reports unclassified failures (network, rate limits) as
            # USERNAME_PASSWORD_ERROR with its own text; prefer that text.
            text = data.message or LOGIN_ERRORS.get(name, "Sign-in failed.")
            if name in RETRY_STEP:
                self.login.update(step=RETRY_STEP[name], error=text)
            else:
                self.reset_login(text)

    def on_user(self, kind, data):
        if kind == "syncStartedEvent":
            self.sync[data.userID] = {"progress": 0.0, "remaining_ms": 0}
        elif kind == "syncProgressEvent":
            self.sync[data.userID] = {"progress": data.progress, "remaining_ms": data.remainingMs}
        elif kind == "syncFinishedEvent":
            self.sync.pop(data.userID, None)
        elif kind == "userDisconnected":
            self.notice(f"{data.username} was signed out by Proton. Sign in again.")
        elif kind == "userBadEvent":
            self.notice(f"Synchronization problem: {data.errorMessage}")
        elif kind == "imapLoginFailedEvent":
            self.notice(f"A mail client used a wrong password for {data.username}.")

    def on_mailServerSettings(self, kind, data):
        if kind == "error":
            self.notice("Bridge could not apply the connection setting.")

    def on_keychain(self, kind, data):
        if kind == "hasNoKeychain":
            self.notice("Bridge found no usable keychain. Restart the App.")

    def on_mail(self, kind, data):
        if kind == "addressChangedLogout":
            self.notice(f"The address {data.address} changed. Sign in again.")

    def on_genericError(self, kind, data):
        self.notice("Bridge reported an error. See the App log.")


class Bridge:
    """The Bridge process and an authenticated gRPC client for it."""

    def __init__(self, state):
        self.state = state
        self.process = None
        self.stub = None
        self.metadata = ()
        self.version = ""
        self.stopping = threading.Event()

    def start(self, timeout=120):
        SERVER_CONFIG.unlink(missing_ok=True)
        # Only this process needs the Supervisor token.
        env = {key: value for key, value in os.environ.items() if key != "SUPERVISOR_TOKEN"}
        self.process = subprocess.Popen(BRIDGE, env=env)
        deadline = time.monotonic() + timeout
        while not SERVER_CONFIG.exists() or not SERVER_CONFIG.stat().st_size:
            if self.stopping.is_set():
                raise RuntimeError("Stopped while Bridge was starting")
            if self.process.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError("Bridge did not start its gRPC service")
            time.sleep(0.5)
        time.sleep(0.2)  # the file is written in one go; let the encoder finish
        config = json.loads(SERVER_CONFIG.read_text(encoding="utf-8"))
        target = f"unix:{config['fileSocketPath']}" if config.get("fileSocketPath") else f"127.0.0.1:{config['port']}"
        channel = grpc.secure_channel(
            target,
            grpc.ssl_channel_credentials(config["cert"].encode("ascii")),
            options=(("grpc.ssl_target_name_override", "127.0.0.1"),),
        )
        grpc.channel_ready_future(channel).result(timeout=max(1, deadline - time.monotonic()))
        self.stub = bridge_pb2_grpc.BridgeStub(channel)
        self.metadata = (("server-token", config["token"]),)
        threading.Thread(target=self.stream_events, daemon=True).start()
        self.call("GuiReady")
        # No telemetry, and no self-update: Home Assistant updates the App image.
        self.call("SetIsTelemetryDisabled", wrappers_pb2.BoolValue(value=True))
        self.call("SetIsAutomaticUpdateOn", wrappers_pb2.BoolValue(value=False))
        self.version = self.call("Version").value
        self.require_ssl()

    def call(self, method, request=EMPTY, timeout=30):
        return getattr(self.stub, method)(request, metadata=self.metadata, timeout=timeout)

    def stream_events(self):
        # Bridge quits when its stream client goes away, so the stream is never
        # reopened: the App exits with Bridge and Home Assistant restarts it.
        request = bridge_pb2.EventStreamRequest(ClientPlatform="Home Assistant")
        try:
            for event in self.stub.RunEventStream(request, metadata=self.metadata):
                try:
                    self.state.apply(event)
                except Exception as error:  # noqa: BLE001 - one odd event must not stop the stream
                    print(f"[WARN] Ignored a Bridge event: {type(error).__name__}", flush=True)
        except grpc.RpcError as error:
            if not self.stopping.is_set():
                print(f"[WARN] Bridge event stream ended: {error.code().name}", flush=True)

    def stop(self):
        if self.process and self.process.poll() is None:
            try:
                # Stays below the App's 30 second stop timeout.
                self.call("Quit", timeout=3)
                self.process.wait(timeout=15)
            except (grpc.RpcError, subprocess.TimeoutExpired):
                self.process.terminate()
                self.process.wait(timeout=5)

    # Page actions ---------------------------------------------------------

    def snapshot(self):
        users = self.call("GetUserList").users
        settings = self.call("MailServerSettings")
        with self.state.lock:
            return {
                "version": self.version,
                "hostname": socket.gethostname(),
                "network": network(),
                "internet": self.state.internet,
                "imap": {"port": IMAP_PORT, "ssl": settings.useSSLForImap},
                "smtp": {"port": SMTP_PORT, "ssl": settings.useSSLForSmtp},
                "login": dict(self.state.login),
                "notices": list(self.state.notices),
                "users": [
                    {
                        "id": user.id,
                        "username": user.username,
                        "addresses": list(user.addresses),
                        "state": bridge_pb2.UserState.Name(user.state),
                        "split_mode": user.splitMode,
                        "used_bytes": user.usedBytes,
                        "total_bytes": user.totalBytes,
                        "sync": self.state.sync.get(user.id),
                    }
                    for user in users
                ],
            }

    def credentials(self, user_id):
        user = self.call("GetUser", wrappers_pb2.StringValue(value=user_id))
        return {"addresses": list(user.addresses), "password": user.password.decode("utf-8")}

    def login_call(self, method, request):
        """A failed sign-in call ends the flow, so the page never waits forever."""
        try:
            self.call(method, request)
        except grpc.RpcError:
            with self.state.lock:
                self.state.reset_login("Bridge did not accept the sign-in request. Try again.")
            raise

    def login(self, username, password):
        with self.state.lock:
            self.state.reset_login()
            self.state.login.update(step="pending", username=username)
            self.state.login_password = password
            timer = threading.Timer(LOGIN_TIMEOUT, self.state.expire_login, (self.state.login,))
        timer.daemon = True
        timer.start()
        self.login_call("Login", bridge_pb2.LoginRequest(username=username, password=encode(password)))

    def login_hv(self):
        """Repeat the sign-in after the human verification was solved in the browser."""
        with self.state.lock:
            username, password = self.state.login["username"], self.state.login_password
            self.state.login.update(step="pending", error="", hv_url="")
        if password is None:
            raise ValueError("Start the sign-in again.")
        request = bridge_pb2.LoginRequest(username=username, password=encode(password), useHvDetails=True)
        self.login_call("Login", request)

    def login_step(self, method, secret):
        with self.state.lock:
            username = self.state.login["username"]
            self.state.login.update(step="pending", error="")
        self.login_call(method, bridge_pb2.LoginRequest(username=username, password=encode(secret)))

    def login_abort(self):
        with self.state.lock:
            username = self.state.login["username"]
            self.state.reset_login()
        self.call("LoginAbort", bridge_pb2.LoginAbortRequest(username=username))

    def require_ssl(self):
        """IMAP and SMTP with implicit SSL only, set at every start.

        With STARTTLS, Bridge accepts a login before the client switched to TLS,
        so a client that skips STARTTLS would send the password in clear text
        through the network.
        """
        current = self.call("MailServerSettings")
        if not (current.useSSLForImap and current.useSSLForSmtp):
            self.call(
                "SetMailServerSettings",
                bridge_pb2.ImapSmtpSettings(
                    imapPort=current.imapPort, smtpPort=current.smtpPort,
                    useSSLForImap=True, useSSLForSmtp=True,
                ),
            )


def required(body, key):
    value = body.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing {key}.")
    return value.strip() if key in ("username", "code") else value


def routes(bridge):
    """POST endpoints: path pattern -> handler(match, body)."""
    user = r"/api/users/([A-Za-z0-9_=-]+)"
    return [
        (r"/api/login", lambda m, b: bridge.login(required(b, "username"), required(b, "password"))),
        (r"/api/login/2fa", lambda m, b: bridge.login_step("Login2FA", required(b, "code"))),
        (r"/api/login/mailbox-password", lambda m, b: bridge.login_step("Login2Passwords", required(b, "password"))),
        (r"/api/login/verified", lambda m, b: bridge.login_hv()),
        (r"/api/login/abort", lambda m, b: bridge.login_abort()),
        (rf"{user}/logout", lambda m, b: bridge.call("LogoutUser", wrappers_pb2.StringValue(value=m[1]))),
        (rf"{user}/remove", lambda m, b: bridge.call("RemoveUser", wrappers_pb2.StringValue(value=m[1]))),
        (rf"{user}/split-mode", lambda m, b: bridge.call(
            "SetUserSplitMode", bridge_pb2.UserSplitModeRequest(userID=m[1], active=b.get("active") is True))),
    ]


def make_handler(bridge):
    post_routes = [(re.compile(pattern), action) for pattern, action in routes(bridge)]
    credentials = re.compile(r"/api/users/([A-Za-z0-9_=-]+)/credentials")

    class Handler(BaseHTTPRequestHandler):
        server_version = "ProtonBridgeUI"

        def log_message(self, *args):
            pass  # requests carry passwords and codes; never log them

        def reply(self, status, body, content_type="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def allowed(self):
            if self.client_address[0] in ALLOWED_CLIENTS:
                return True
            self.reply(403, {"error": "Only reachable through Home Assistant."})
            return False

        def run(self, action):
            try:
                self.reply(200, action() or {})
            except ValueError as error:
                self.reply(400, {"error": str(error)})
            except grpc.RpcError as error:
                self.reply(502, {"error": f"Bridge: {error.details() or error.code().name}"})

        def do_GET(self):
            if not self.allowed():
                return
            path = self.path.split("?", 1)[0]
            if path == "/":
                self.reply(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            elif path == "/api/state":
                self.run(bridge.snapshot)
            elif match := credentials.fullmatch(path):
                self.run(lambda: bridge.credentials(match[1]))
            else:
                self.reply(404, {"error": "Not found."})

        def do_POST(self):
            if not self.allowed():
                return
            # A JSON content type cannot be sent cross-site without a CORS preflight.
            if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
                self.reply(415, {"error": "Expected JSON."})
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(max(0, min(length, 65536))) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError
            except ValueError:
                self.reply(400, {"error": "Invalid request."})
                return
            path = self.path.split("?", 1)[0]
            for pattern, action in post_routes:
                if match := pattern.fullmatch(path):
                    self.run(lambda: action(match, body))
                    return
            self.reply(404, {"error": "Not found."})

    return Handler


def main():
    state = State()
    bridge = Bridge(state)
    server = ThreadingHTTPServer(("0.0.0.0", UI_PORT), make_handler(bridge))
    server.daemon_threads = True

    # Installed before Bridge starts, so a stop during the start closes Bridge cleanly.
    def shutdown(*_):
        if not bridge.stopping.is_set():
            bridge.stopping.set()
            threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    try:
        bridge.start()
    except RuntimeError:
        if not bridge.stopping.is_set():
            raise
    if bridge.stopping.is_set():
        bridge.stop()
        return
    print(f"[INFO] Proton Mail Bridge {bridge.version} is running", flush=True)

    def watch():
        bridge.process.wait()
        if not bridge.stopping.is_set():
            print(f"[ERROR] Bridge exited with code {bridge.process.returncode}", flush=True)
            os._exit(1)

    threading.Thread(target=watch, daemon=True).start()
    server.serve_forever()
    print("[INFO] Stopping Bridge", flush=True)
    bridge.stop()


if __name__ == "__main__":
    main()
