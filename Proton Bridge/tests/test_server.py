"""Tests for the web UI, run inside the built image where gRPC and the stubs exist:
    docker run --rm -v "$PWD/Proton Bridge/tests:/tests:ro" -e PYTHONPATH=/app \
      --entrypoint python3 <image> -m unittest discover -s /tests -p "test_server.py" -v
"""
import base64
import http.client
import json
import os
import socket
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import grpc
from google.protobuf import wrappers_pb2

import bridge_pb2 as pb
import server


def event(**kwargs):
    return pb.StreamEvent(**kwargs)


def login_event(**kwargs):
    return event(login=pb.LoginEvent(**kwargs))


def user_event(**kwargs):
    return event(user=pb.UserEvent(**kwargs))


class StateTests(unittest.TestCase):
    def setUp(self):
        self.state = server.State()
        self.state.login.update(step="pending", username="max@example.com")
        self.state.login_password = "secret"

    def test_two_factor_and_mailbox_password_steps(self):
        self.state.apply(login_event(tfaRequested=pb.LoginTfaRequestedEvent(username="max@example.com")))
        self.assertEqual(self.state.login["step"], "2fa")
        self.state.apply(login_event(twoPasswordRequested=pb.LoginTwoPasswordsRequestedEvent()))
        self.assertEqual(self.state.login["step"], "two_passwords")
        self.state.apply(login_event(tfaOrFidoRequested=pb.LoginTfaOrFidoRequestedEvent()))
        self.assertEqual(self.state.login["step"], "2fa")

    def test_wrong_code_can_be_retried(self):
        self.state.apply(login_event(error=pb.LoginErrorEvent(type=pb.TFA_ERROR)))
        self.assertEqual(self.state.login["step"], "2fa")
        self.assertIn("Incorrect two-factor code", self.state.login["error"])
        self.assertEqual(self.state.login_password, "secret")

    def test_fatal_error_ends_the_sign_in_and_forgets_the_password(self):
        self.state.apply(login_event(error=pb.LoginErrorEvent(type=pb.USERNAME_PASSWORD_ERROR)))
        self.assertEqual(self.state.login["step"], "idle")
        self.assertEqual(self.state.login["error"], "Incorrect email address or password.")
        self.assertIsNone(self.state.login_password)

    def test_bridge_text_is_preferred_for_unclassified_errors(self):
        self.state.apply(login_event(error=pb.LoginErrorEvent(type=pb.USERNAME_PASSWORD_ERROR,
                                                              message="Too many requests")))
        self.assertEqual(self.state.login["error"], "Too many requests")

    def test_generic_error_has_no_inner_oneof(self):
        self.state.apply(event(genericError=pb.GenericErrorEvent(code=pb.UNKNOWN_ERROR)))
        self.assertIn("Bridge reported an error", self.state.notices[-1]["text"])

    def test_human_verification_keeps_the_password_for_the_retry(self):
        self.state.apply(login_event(hvRequested=pb.LoginHvRequestedEvent(hvUrl="https://verify.proton.me/x")))
        self.assertEqual(self.state.login["step"], "hv")
        self.assertEqual(self.state.login["hv_url"], "https://verify.proton.me/x")
        self.assertEqual(self.state.login_password, "secret")

    def test_security_key_only_accounts_are_explained(self):
        self.state.apply(login_event(fidoRequested=pb.LoginFidoRequestedEvent()))
        self.assertEqual(self.state.login["step"], "idle")
        self.assertIn("authenticator app", self.state.login["error"])

    def test_finished_resets_the_flow(self):
        self.state.apply(login_event(finished=pb.LoginFinishedEvent(userID="u1")))
        self.assertEqual(self.state.login, {"step": "idle", "username": "", "error": "", "hv_url": ""})
        self.assertIsNone(self.state.login_password)

    def test_sync_progress_per_user(self):
        self.state.apply(user_event(syncStartedEvent=pb.SyncStartedEvent(userID="u1")))
        self.state.apply(user_event(syncProgressEvent=pb.SyncProgressEvent(userID="u1", progress=0.5, remainingMs=9000)))
        self.assertEqual(self.state.sync["u1"], {"progress": 0.5, "remaining_ms": 9000})
        self.state.apply(user_event(syncFinishedEvent=pb.SyncFinishedEvent(userID="u1")))
        self.assertNotIn("u1", self.state.sync)

    def test_notices_are_capped(self):
        for number in range(15):
            self.state.apply(user_event(userDisconnected=pb.UserDisconnectedEvent(username=f"user{number}")))
        self.assertEqual(len(self.state.notices), 10)
        self.assertIn("user14", self.state.notices[-1]["text"])

    def test_internet_status_and_empty_events(self):
        self.state.apply(event(app=pb.AppEvent(internetStatus=pb.InternetStatusEvent(connected=False))))
        self.assertIs(self.state.internet, False)
        self.state.apply(event())
        self.state.apply(event(app=pb.AppEvent()))


class FakeStub:
    def __init__(self, fail=()):
        self.calls = []
        self.fail = fail

    def __getattr__(self, method):
        def call(request, metadata=None, timeout=None):
            self.calls.append((method, request))
            if method in self.fail:
                raise FakeRpcError()
            if method == "MailServerSettings":
                return pb.ImapSmtpSettings(imapPort=1143, smtpPort=1025, useSSLForImap=False, useSSLForSmtp=False)
            return None
        return call


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.bridge = server.Bridge(server.State())
        self.bridge.stub = FakeStub()

    def test_login_sends_the_password_base64_encoded(self):
        self.bridge.login("max@example.com", "pä ss")
        method, request = self.bridge.stub.calls[-1]
        self.assertEqual(method, "Login")
        self.assertEqual(base64.b64decode(request.password).decode(), "pä ss")
        self.assertEqual(self.bridge.state.login["step"], "pending")

    def test_failed_sign_in_call_ends_the_flow(self):
        self.bridge.stub = FakeStub(fail=("Login",))
        with self.assertRaises(grpc.RpcError):
            self.bridge.login("max@example.com", "secret")
        self.assertEqual(self.bridge.state.login["step"], "idle")
        self.assertIn("did not accept", self.bridge.state.login["error"])
        self.assertIsNone(self.bridge.state.login_password)

    def test_second_factor_uses_the_pending_username(self):
        self.bridge.login("max@example.com", "secret")
        self.bridge.login_step("Login2FA", "123456")
        method, request = self.bridge.stub.calls[-1]
        self.assertEqual((method, request.username), ("Login2FA", "max@example.com"))
        self.assertEqual(base64.b64decode(request.password), b"123456")

    def test_verified_login_repeats_with_hv_details(self):
        self.bridge.login("max@example.com", "secret")
        self.bridge.login_hv()
        method, request = self.bridge.stub.calls[-1]
        self.assertEqual(method, "Login")
        self.assertTrue(request.useHvDetails)
        self.bridge.state.reset_login()
        with self.assertRaises(ValueError):
            self.bridge.login_hv()

    def test_imap_and_smtp_always_use_ssl_and_keep_bridge_ports(self):
        self.bridge.require_ssl()
        method, request = self.bridge.stub.calls[-1]
        self.assertEqual(method, "SetMailServerSettings")
        self.assertEqual((request.imapPort, request.smtpPort), (1143, 1025))
        self.assertEqual((request.useSSLForImap, request.useSSLForSmtp), (True, True))


class SecretTests(unittest.TestCase):
    def test_an_unfinished_sign_in_forgets_the_password(self):
        state = server.State()
        state.login.update(step="hv", username="max@example.com")
        state.login_password = "secret"
        state.expire_login({"step": "hv"})  # an older sign-in: nothing happens
        self.assertEqual(state.login_password, "secret")
        state.expire_login(state.login)
        self.assertIsNone(state.login_password)
        self.assertEqual(state.login["step"], "idle")
        self.assertIn("timed out", state.login["error"])

    def test_bridge_runs_without_the_supervisor_token(self):
        bridge = server.Bridge(server.State())
        bridge.stopping.set()
        with tempfile.TemporaryDirectory() as tmp, \
                patch.dict(os.environ, {"SUPERVISOR_TOKEN": "token"}), \
                patch.object(server, "SERVER_CONFIG", Path(tmp) / "grpcServerConfig.json"), \
                patch.object(server.subprocess, "Popen") as popen:
            with self.assertRaises(RuntimeError):
                bridge.start()
        self.assertNotIn("SUPERVISOR_TOKEN", popen.call_args.kwargs["env"])
        self.assertIn("HOME", popen.call_args.kwargs["env"])


class NetworkTests(unittest.TestCase):
    def setUp(self):
        self.original = server.supervisor
        server._network.update(time=0.0, value=None)

    def tearDown(self):
        server.supervisor = self.original
        server._network.update(time=0.0, value=None)

    def test_primary_address_and_open_host_ports(self):
        answers = {
            "/addons/self/info": {"network": {"9143/tcp": 1143, "9025/tcp": None}},
            "/network/info": {"interfaces": [
                {"primary": False, "ipv4": {"address": ["172.17.0.1/16"]}},
                {"primary": True, "ipv4": {"address": ["192.168.4.2/24"]}},
            ]},
        }
        server.supervisor = answers.__getitem__
        self.assertEqual(server.network(), {"host": "192.168.4.2", "imap_port": 1143, "smtp_port": None})

    def test_unknown_when_the_supervisor_is_not_reachable(self):
        def fail(path):
            raise OSError("no supervisor")
        server.supervisor = fail
        self.assertEqual(server.network(), {"host": None, "imap_port": None, "smtp_port": None})


class FakeRpcError(grpc.RpcError):
    def details(self):
        return "unavailable"

    def code(self):
        return grpc.StatusCode.UNAVAILABLE


class FakeBridge:
    def __init__(self):
        self.calls = []

    def snapshot(self):
        return {"users": []}

    def credentials(self, user_id):
        raise FakeRpcError()

    def call(self, method, request=None, timeout=30):
        self.calls.append((method, request))

    def login(self, username, password):
        self.calls.append(("login", username, password))


class HandlerTests(unittest.TestCase):
    def setUp(self):
        self.bridge = FakeBridge()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(self.bridge))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.allowed = set(server.ALLOWED_CLIENTS)

    def tearDown(self):
        server.ALLOWED_CLIENTS.clear()
        server.ALLOWED_CLIENTS.update(self.allowed)
        self.server.shutdown()
        self.server.server_close()

    def request(self, method, path, body=None, content_type="application/json"):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=10)
        headers = {"Content-Type": content_type} if body is not None else {}
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        data = response.read()
        connection.close()
        return response.status, data

    def test_page_and_state(self):
        status, data = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"<title>Proton Bridge</title>", data)
        self.assertEqual(self.request("GET", "/api/state"), (200, b'{"users": []}'))

    def test_only_ingress_and_the_container_may_connect(self):
        server.ALLOWED_CLIENTS.clear()
        self.assertEqual(self.request("GET", "/")[0], 403)
        self.assertEqual(self.allowed, {"172.30.32.2", "127.0.0.1"})

    def test_post_requires_json(self):
        status, _ = self.request("POST", "/api/login", "username=x", "application/x-www-form-urlencoded")
        self.assertEqual(status, 415)
        self.assertEqual(self.bridge.calls, [])

    def test_login_and_missing_fields(self):
        body = json.dumps({"username": " max@example.com ", "password": " secret "})
        self.assertEqual(self.request("POST", "/api/login", body)[0], 200)
        self.assertEqual(self.bridge.calls[-1], ("login", "max@example.com", " secret "))
        self.assertEqual(self.request("POST", "/api/login", json.dumps({"username": "x"}))[0], 400)
        self.assertEqual(self.request("POST", "/api/login", "[]")[0], 400)

    def test_user_actions(self):
        self.assertEqual(self.request("POST", "/api/users/abc_D-1==/logout", "{}")[0], 200)
        method, request = self.bridge.calls[-1]
        self.assertEqual((method, request), ("LogoutUser", wrappers_pb2.StringValue(value="abc_D-1==")))
        self.request("POST", "/api/users/u1/split-mode", json.dumps({"active": True}))
        self.assertEqual(self.bridge.calls[-1][1], pb.UserSplitModeRequest(userID="u1", active=True))
        self.assertEqual(self.request("POST", "/api/users/../logout", "{}")[0], 404)

    def test_a_negative_content_length_is_answered_at_once(self):
        with socket.create_connection(self.server.server_address, timeout=5) as client:
            client.sendall(b"POST /api/login HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\n"
                           b"Content-Length: -1\r\n\r\n")
            self.assertIn(b" 400 ", client.recv(200))

    def test_bridge_errors_are_reported(self):
        status, data = self.request("GET", "/api/users/u1/credentials")
        self.assertEqual(status, 502)
        self.assertEqual(json.loads(data), {"error": "Bridge: unavailable"})


if __name__ == "__main__":
    unittest.main()
