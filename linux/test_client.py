import contextlib
import hashlib
import http.server
import json
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from client import GATEWAYS, Api, ClientError, Session, Unauthorized, account_key, agent_error, run_agent, sign_in
from i18n import tr
from session import AccountSession


@contextlib.contextmanager
def local_http(handle):
    class Handler(http.server.BaseHTTPRequestHandler):
        do_GET = do_POST = handle

        def log_message(self, *_args):
            pass

    with http.server.HTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            worker.join()


class OAuthTests(unittest.TestCase):
    def run_sign_in(self, cancel_exchange=False):
        cancelled = threading.Event()
        callbacks = []
        received = []
        browser = []
        test = self
        issued = Session("access-fixture", "refresh-fixture", 100)

        class OAuthApi(Api):
            def exchange(self, code, verifier, redirect):
                received.append((code, verifier, redirect))
                if cancel_exchange:
                    cancelled.set()
                return issued

        def open_browser(url):
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            redirect = query["redirect_uri"][0]
            state = query["state"][0]
            browser.append(query)

            def send():
                for values in ({"state": "foreign", "error": "denied"}, {"error": "denied"},
                               {"state": [state, state], "code": "duplicate"}, {"state": state, "code": "valid"}):
                    try:
                        with urllib.request.urlopen(redirect + "?" + urllib.parse.urlencode(values, doseq=True), timeout=2) as res:
                            callbacks.append(res.status)
                    except urllib.error.HTTPError as exc:
                        callbacks.append(exc.code)
                        exc.close()

            browser.append(threading.Thread(target=send, daemon=True))
            browser[1].start()

        result = sign_in(OAuthApi(), open_browser, cancelled, timeout=3)
        browser[1].join(timeout=3)
        test.assertEqual(callbacks, [400, 400, 400, 200])
        test.assertEqual(len(received), 1)
        code, verifier, redirect = received[0]
        test.assertEqual(code, "valid")
        test.assertEqual(redirect, browser[0]["redirect_uri"][0])
        challenge = browser[0]["code_challenge"][0]
        import base64
        test.assertEqual(challenge, base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("="))
        return result, issued

    def test_foreign_callbacks_do_not_settle_the_listener(self):
        completed, issued = self.run_sign_in()
        self.assertIs(completed, issued)

    def test_cancel_after_exchange_started_drops_returned_tokens(self):
        completed, _ = self.run_sign_in(cancel_exchange=True)
        self.assertIsNone(completed)

    def test_redirect_does_not_send_refresh_token_to_the_other_origin(self):
        received = []

        def destination(req):
            received.append(req.rfile.read(int(req.headers.get("Content-Length", 0))))
            req.send_error(500)

        def redirect(req):
            req.rfile.read(int(req.headers["Content-Length"]))
            req.send_response(307)
            req.send_header("Location", sink + "/receive")
            req.end_headers()

        with local_http(destination) as sink, local_http(redirect) as source:
            with self.assertRaisesRegex(ClientError, "HTTP 307"):
                Api(origin=source).refresh(Session("access-fixture", "refresh-fixture", 100))
            self.assertEqual(received, [])


def reply(req, data, status=200, code=0):
    req.send_response(status)
    req.send_header("Content-Type", "application/json")
    req.end_headers()
    req.wfile.write(json.dumps({"code": code, "data": data}).encode())


class KeyTests(unittest.TestCase):
    def setUp(self):
        self.session = Session("access-fixture", "refresh-fixture", time.time() + 3600)
        self.row = {"id": 5, "name": "first", "status": "active", "key": "fixture-key"}

    def account(self, origin, store=None):
        account = AccountSession(Api(origin=origin), store)
        account.current, account.name = self.session, "Test"
        return account

    def test_paginated_keys_keep_distinct_scopes_and_first_duplicate(self):
        requests = []

        def handle(req):
            url = urllib.parse.urlsplit(req.path)
            query = urllib.parse.parse_qs(url.query)
            scope = query.get("scope", [None])[0]
            page = int(query["page"][0])
            requests.append((url.path, scope, page, query.get("page_size"), req.headers.get("Authorization")))
            first = dict(self.row, key=f"fixture-{scope}", expires_at="2099-01-01T00:00:00Z")
            second = dict(self.row, id=6, expires_at="2099-01-01T00:00:00.123456789+02:00")
            items = [first] if page == 1 else [dict(first, name="duplicate"), second]
            reply(req, {"pages": 2, "items": items})

        with local_http(handle) as origin:
            keys, warning = self.account(origin).load_keys()
        self.assertEqual(warning, "")
        self.assertEqual(requests, [("/api/v1/keys", scope, page, ["100"], "Bearer access-fixture")
                                    for scope in ("personal", "team") for page in (1, 2)])
        self.assertEqual([(k.scope, k.id, k.name) for k in keys],
                         [(scope, i, "first") for scope in ("personal", "team") for i in (5, 6)])
        self.assertEqual(keys[2].secret, "fixture-team")

    def test_active_full_values_and_protocols_only(self):
        for invalid in ({"status": "inactive"}, {"team_owner_disabled": True}, {"team_owner_disabled": "true"},
                        {"expires_at": "2020-01-01T00:00:00Z"}, {"expires_at": "2099-01-01T00:00:00"},
                        {"expires_at": "invalid"}):
            with self.subTest(invalid=invalid):
                self.assertIsNone(account_key(dict(self.row, **invalid)))
        for value in (None, "", "x*", "x•", "key value", "ab\ncd", "!cmd", "$VAR", "_VAR", "x" * 4097):
            self.assertIsNone(account_key(dict(self.row, key=value)))
        key = account_key(dict(self.row, name="test fixture-key", routing_mode="auto",
                               group={"allowed_client_protocols": []}))
        self.assertNotIn(key.secret, key.name)
        self.assertNotIn(key.secret, repr(key))
        self.assertTrue(key.supports("claude") and key.supports("codex"))
        chat = account_key(dict(self.row, group={"allowed_client_protocols": ["openai_chat_completions"]}))
        self.assertTrue(chat.supports("omp"))
        self.assertFalse(chat.supports("claude") or chat.supports("codex"))

    def test_team_denied_keeps_personal_keys_and_login(self):
        def handle(req):
            if "scope=team" in req.path:
                reply(req, "private upstream diagnostic", status=403)
            else:
                reply(req, {"pages": 1, "items": [self.row]})

        with local_http(handle) as origin:
            account = self.account(origin)
            keys, warning = account.load_keys()
        self.assertIs(account.current, self.session)
        self.assertEqual([k.scope for k in keys], ["personal"])
        self.assertEqual(warning, tr("Team keys: {error}", error=tr("This session cannot access these API keys. You are still signed in.")))
        self.assertNotIn("private", warning)

    def test_panel_failure_or_bad_page_does_not_hide_team_keys(self):
        for code, pages in ((42, 1), (0, True), (0, 10001)):
            def handle(req):
                if "scope=personal" in req.path:
                    reply(req, {"pages": pages, "items": [self.row]}, code=code)
                else:
                    reply(req, {"pages": 1, "items": [self.row]})

            with self.subTest(code=code, pages=pages), local_http(handle) as origin:
                keys, warning = self.account(origin).load_keys()
                self.assertEqual([k.scope for k in keys], ["team"])
                self.assertTrue(warning)
                self.assertNotIn(self.row["key"], warning)

    def test_401_after_personal_page_retries_once_with_rotated_session(self):
        refreshes = []

        def handle(req):
            if req.path == "/api/v1/auth/refresh":
                refreshes.append(json.loads(req.rfile.read(int(req.headers["Content-Length"]))))
                reply(req, {"access_token": "new-access", "refresh_token": "new-refresh"})
            elif req.headers.get("Authorization") == "Bearer new-access":
                reply(req, {"pages": 1, "items": [self.row]})
            elif "scope=personal" in req.path:
                reply(req, {"pages": 1, "items": [dict(self.row, name="stale")]})
            else:
                reply(req, None, status=401)

        class Store:
            def save(self, session):
                self.saved = session

        with local_http(handle) as origin:
            account = self.account(origin, Store())
            keys, warning = account.load_keys()
        self.assertEqual(refreshes, [{"client_id": "desktop", "refresh_token": "refresh-fixture"}])
        self.assertEqual(warning, "")
        self.assertEqual([k.name for k in keys], ["first", "first"])
        self.assertIs(account.current, account.store.saved)
        self.assertEqual(account.current.refresh, "new-refresh")

    def test_gateway_refusal_is_not_an_oauth_failure(self):
        def handle(req):
            reply(req, self.row, status=401)

        with local_http(handle) as origin, self.assertRaises(ClientError) as caught:
            Api().request(origin + "/models", token=self.row["key"])
        self.assertNotIsInstance(caught.exception, Unauthorized)
        self.assertNotIn(self.row["key"], str(caught.exception))


class AgentTests(unittest.TestCase):
    def test_real_runner_partial_preview_conflict_apply_and_restore(self):
        node = shutil.which("node")
        if not node or int(subprocess.check_output([node, "-p", "process.versions.node.split('.')[0]"])) < 22:
            self.skipTest("AgentSetup requires Node.js 22+")
        with tempfile.TemporaryDirectory() as directory:
            resources = Path(directory).resolve()
            (resources / "node").symlink_to(node)
            (resources / "AgentSetup").symlink_to(Path(__file__).resolve().parents[1] / "Sources/Resources/AgentSetup")
            home = resources / "home"
            home.mkdir(mode=0o700)
            target = home / ".pi/agent/models.json"
            secret = "fixture-agent-key"
            request = {"operation": "preview", "agentIds": ["pi", "claude"],
                       "value": {"apiKey": secret, "baseUrl": GATEWAYS[0], "protocols": None,
                                 "models": [{"id": "route/text", "protocols": ["openai_chat_completions"]}]}}
            preview = run_agent(resources, home, request)
            self.assertFalse(target.exists())
            self.assertNotIn(secret, json.dumps(preview))
            self.assertIn(str(target), [change["path"] for change in preview["changes"]])
            self.assertEqual(preview["failures"], [{"agentId": "claude", "error": "noCompatibleModels"}])
            apply = dict(request, operation="apply", fingerprint=preview["fingerprint"])
            with self.assertRaises(ClientError) as caught:
                run_agent(resources, home, dict(apply, value=dict(request["value"], apiKey="different-key")))
            self.assertEqual(str(caught.exception), agent_error("conflict"))
            self.assertFalse(target.exists())
            report = run_agent(resources, home, apply)
            self.assertIn(secret, target.read_text())
            self.assertNotIn(secret, json.dumps(report))
            restore = {"operation": "previewRestore", "agentIds": ["pi"]}
            before = run_agent(resources, home, restore)
            run_agent(resources, home, dict(restore, operation="restore", fingerprint=before["fingerprint"]))
            self.assertFalse(target.exists())


class SessionTests(unittest.TestCase):
    def test_failed_delete_does_not_restore_session_on_relaunch(self):
        session = Session("access-fixture", "refresh-fixture", 100)

        class Store:
            saved = session
            fail = True
            loads = 0

            def is_blocked(self):
                return marker.exists()

            def block_restore(self):
                marker.touch()

            def unblock_restore(self):
                marker.unlink(missing_ok=True)

            def load(self):
                self.loads += 1
                return self.saved

            def clear(self):
                if self.fail:
                    raise ClientError("Keyring unavailable")
                self.saved = None

        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "restore-blocked"
            store = Store()
            first = AccountSession(None, store)
            first.current = session
            with self.assertRaises(ClientError) as caught:
                first.forget()
            self.assertEqual(str(caught.exception), tr("Automatic sign-in is blocked. Unlock the system keyring and restart to retry deletion."))
            self.assertIsNone(first.current)
            self.assertTrue(marker.exists())
            self.assertIs(store.saved, session)

            store.fail = False
            relaunched = AccountSession(None, store)
            relaunched.restore()
            self.assertEqual(store.loads, 0)
            self.assertIsNone(relaunched.current)
            self.assertIsNone(store.saved)
            self.assertFalse(marker.exists())
