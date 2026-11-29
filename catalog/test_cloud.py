"""Away from home: the tunnel's requests, the host check, and the settings page."""
import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import override_settings

from inventory_hub import cloud
from inventory_hub.server import read_hub, write_hub

from . import branding
from .test_hub import PASSWORD, TOKEN, HubTestCase

HOST = "smith.example.app"
LINKED = {"service": "https://example.app", "account": "a@example.com", "hostname": HOST,
          "url": f"https://{HOST}", "sticker_base": "https://example.app/i/smith", "tunnel_token": "secret", "on": True}
REMOTE = {"inventory.remote": True, "HTTP_HOST": HOST, "REMOTE_ADDR": "203.0.113.9", "wsgi.url_scheme": "https"}


def fake_controller(on=True):
    controller = mock.MagicMock(hostname=HOST if on else "", on=on)
    controller.status.return_value = "connected" if on else "off"
    controller.tunnel.problem = ""
    return controller


class CloudTestCase(HubTestCase):
    def setUp(self):
        super().setUp()
        self.owner = get_user_model().objects.create_superuser("owner", password=PASSWORD)
        branding.save(self.data, {"house": "Smith"})
        hosts = override_settings(ALLOWED_HOSTS=["testserver", HOST])  # what cloud._allow_host does when on
        hosts.enable()
        self.addCleanup(hosts.disable)
        for patcher in (mock.patch.object(cloud, "controller", None),
                        mock.patch.object(cloud, "URL_FILE", self.data / "no-cloud-url.txt")):
            patcher.start()
            self.addCleanup(patcher.stop)

    def link(self, **changes):
        hub = read_hub(self.data)
        write_hub(self.data, {**hub, "cloud": {**LINKED, **changes}})


class TunnelRequests(CloudTestCase):
    def run_wrapped(self, environ):
        seen = {}

        def app(env, start_response):
            seen.update(env)
            return []
        cloud.remote_app(app)(environ, lambda *a: None)
        return seen

    def test_visitor_address_comes_from_cloudflare_and_is_never_this_computer(self):
        seen = self.run_wrapped({"REMOTE_ADDR": "127.0.0.1", "HTTP_CF_CONNECTING_IP": "198.51.100.4"})
        self.assertEqual(seen["REMOTE_ADDR"], "198.51.100.4")
        self.assertEqual(seen["wsgi.url_scheme"], "https")
        self.assertTrue(seen["inventory.remote"])
        for forged in ("127.0.0.1", "::1", "0.0.0.0", "not an address", ""):
            seen = self.run_wrapped({"REMOTE_ADDR": "127.0.0.1", "HTTP_CF_CONNECTING_IP": forged})
            self.assertEqual(seen["REMOTE_ADDR"], "0.0.0.0", forged)
        self.assertEqual(self.run_wrapped({"REMOTE_ADDR": "127.0.0.1"})["REMOTE_ADDR"], "0.0.0.0")

    def test_remote_requests_need_the_hub_address_and_remote_access_on(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get("/inventory/", **REMOTE).status_code, 400)  # off: nothing gets in
        with mock.patch.object(cloud, "controller", fake_controller()):
            response = self.client.get("/inventory/", **REMOTE)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(self.client.get("/inventory/", **{**REMOTE, "HTTP_HOST": "evil.example"}).status_code, 400)
            # The tunnel's private server never answers to home-network names either.
            self.assertEqual(self.client.get("/inventory/", **{**REMOTE, "HTTP_HOST": "127.0.0.1"}).status_code, 400)

    def test_cookies_are_secure_over_https(self):
        with mock.patch.object(cloud, "controller", fake_controller()):
            response = self.client.post("/login/", {"username": "owner", "password": PASSWORD}, **REMOTE)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.cookies["sessionid"]["secure"])
        response = self.client.post("/login/", {"username": "owner", "password": PASSWORD})
        self.assertFalse(response.cookies["sessionid"]["secure"])

    @override_settings(INVENTORY_DESKTOP=True, INVENTORY_DESKTOP_TOKEN=TOKEN)
    def test_window_only_actions_are_refused_from_outside(self):
        with mock.patch.object(cloud, "controller", fake_controller()):
            response = self.client.get(f"/_desktop/enter/?t={TOKEN}", **REMOTE)
            self.assertNotEqual(response.status_code, 302)
            self.client.force_login(self.owner)
            with mock.patch("inventory_hub.runtime.set_lan") as set_lan:
                self.client.post("/settings/devices/", {"op": "off"}, **REMOTE)
            set_lan.assert_not_called()


class AwayFromHomePage(CloudTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.owner)

    def test_says_not_available_until_the_cloud_service_is_set(self):
        with mock.patch.dict("os.environ", {"INVENTORY_CLOUD_URL": ""}):
            response = self.client.get("/settings/remote/")
        self.assertContains(response, "isn't available in this version yet")
        self.assertNotContains(response, 'name="password"')

    def test_only_admins_see_it(self):
        get_user_model().objects.create_user("kid", password=PASSWORD)
        self.client.force_login(get_user_model().objects.get(username="kid"))
        self.assertEqual(self.client.get("/settings/remote/").status_code, 404)

    @mock.patch.dict("os.environ", {"INVENTORY_CLOUD_URL": "https://example.app"})
    def test_turning_on_links_the_hub_and_sets_the_sticker_link(self):
        self.assertContains(self.client.get("/settings/remote/"), 'name="slug"')
        calls = []

        def fake_api(path, body=None, token=None, timeout=30):
            calls.append((path, body, token))
            if path == "/api/account":
                return {"token": "t" * 43}
            return {"hostname": HOST, "url": f"https://{HOST}", "tunnel_token": "secret",
                    "sticker_base": "https://example.app/i/smith"}
        with mock.patch.object(cloud, "api", fake_api):
            response = self.client.post("/settings/remote/", {"op": "connect", "email": "A@example.com",
                                                              "password": "long enough 1", "slug": "Smith"})
        self.assertRedirects(response, "/settings/remote/", fetch_redirect_response=False)
        self.assertEqual(calls[0][1], {"email": "A@example.com", "password": "long enough 1", "create": True})
        self.assertEqual(calls[1][1]["slug"], "smith")
        hub = read_hub(self.data)
        self.assertEqual(calls[1][1]["hub_id"], hub["cloud_key"])
        self.assertNotEqual(hub["cloud_key"], hub["id"])  # the public id can't be used to claim the hub
        self.assertEqual(calls[1][2], "t" * 43)
        saved = read_hub(self.data)["cloud"]
        self.assertEqual(saved["hostname"], HOST)
        self.assertTrue(saved["on"])
        self.assertNotIn("password", json.dumps(saved))
        self.assertEqual(branding.load(self.data)["sticker_base"], "https://example.app/i/smith")
        page = self.client.get("/settings/remote/")
        self.assertContains(page, f"https://{HOST}")
        self.assertContains(page, "Turn off")
        self.assertEqual(json.loads(self.client.get("/api/hub/info").content)["remote"], f"https://{HOST}")

    @mock.patch.dict("os.environ", {"INVENTORY_CLOUD_URL": "https://example.app"})
    def test_existing_sticker_link_is_kept_and_cloud_errors_are_shown(self):
        branding.save(self.data, {**branding.load(self.data), "sticker_base": "https://inventory.example.com/i"})
        with mock.patch.object(cloud, "api", side_effect=cloud.CloudError("That address name is taken. Try another.")):
            response = self.client.post("/settings/remote/", {"op": "connect", "email": "a@example.com",
                                                              "password": "long enough 1", "slug": "smith"})
        self.assertContains(response, "That address name is taken")
        self.assertNotIn("cloud", read_hub(self.data))
        self.assertEqual(branding.load(self.data)["sticker_base"], "https://inventory.example.com/i")

    def test_turn_off_on_and_unlink(self):
        self.link()
        self.client.post("/settings/remote/", {"op": "off"})
        self.assertFalse(read_hub(self.data)["cloud"]["on"])
        self.assertEqual(json.loads(self.client.get("/api/hub/info").content)["remote"], "")
        self.client.post("/settings/remote/", {"op": "on"})
        self.assertTrue(read_hub(self.data)["cloud"]["on"])
        self.client.post("/settings/remote/", {"op": "off"})
        self.client.post("/settings/remote/", {"op": "forget"})
        self.assertNotIn("cloud", read_hub(self.data))

    def test_cannot_be_changed_from_outside(self):
        self.link()
        with mock.patch.object(cloud, "controller", fake_controller()):
            response = self.client.post("/settings/remote/", {"op": "off"}, **REMOTE)
        self.assertContains(response, "from your home network")
        self.assertTrue(read_hub(self.data)["cloud"]["on"])

    @override_settings(INVENTORY_DESKTOP=True, INVENTORY_DESKTOP_TOKEN=TOKEN)
    def test_desktop_hub_is_changed_from_its_own_window(self):
        self.link()
        response = self.client.post("/settings/remote/", {"op": "off"}, REMOTE_ADDR="192.168.1.20")
        self.assertContains(response, "from the app on the hub computer")
        self.assertTrue(read_hub(self.data)["cloud"]["on"])
        self.client.post("/settings/remote/", {"op": "off"})  # the window itself (127.0.0.1)
        self.assertFalse(read_hub(self.data)["cloud"]["on"])


class CloudService(CloudTestCase):
    def test_build_can_bake_in_the_address(self):
        (self.data / "no-cloud-url.txt").write_text("https://example.app/\n")
        with mock.patch.dict("os.environ", {"INVENTORY_CLOUD_URL": ""}):
            self.assertEqual(cloud.service_url(), "https://example.app")
        with mock.patch.dict("os.environ", {"INVENTORY_CLOUD_URL": "https://other.example"}):
            self.assertEqual(cloud.service_url(), "https://other.example")

    def test_service_must_be_https(self):
        for url, expected in (("https://example.app/", "https://example.app"), ("http://example.app", ""),
                              ("http://127.0.0.1:8799", "http://127.0.0.1:8799"), ("", "")):
            with mock.patch.dict("os.environ", {"INVENTORY_CLOUD_URL": url}):
                self.assertEqual(cloud.service_url(), expected)

    def test_unreachable_service_gives_a_plain_message(self):
        with mock.patch.dict("os.environ", {"INVENTORY_CLOUD_URL": "http://127.0.0.1:9"}):
            with self.assertRaisesMessage(cloud.CloudError, "Couldn't reach Home Inventory Cloud"):
                cloud.api("/api/hubs", timeout=3)

    def test_controller_runs_the_tunnel_only_while_on(self):
        self.link()
        controller = cloud.RemoteController(lambda e, s: [], self.data)
        with mock.patch.object(cloud, "serve") as serve, mock.patch.object(cloud.Tunnel, "start") as start, \
                mock.patch.object(cloud, "port_free", return_value=True):
            controller.apply()
            serve.assert_called_once()
            self.assertEqual(serve.call_args.args[1:3], ("127.0.0.1", cloud.REMOTE_PORT))
            start.assert_called_once_with("secret")
            self.assertEqual(controller.hostname, HOST)
            self.link(on=False)
            controller.apply()
            self.assertFalse(controller.on)
            serve.return_value.close.assert_called_once()
