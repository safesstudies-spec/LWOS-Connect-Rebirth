import importlib.util
import tempfile
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "lwos_continuity_daemon.py"
spec = importlib.util.spec_from_file_location("lwos_daemon_under_test", MODULE_PATH)
daemon = importlib.util.module_from_spec(spec)
spec.loader.exec_module(daemon)


class MemoryTrustStore:
    def __init__(self):
        self.ids = set()
    def trust(self, device_id):
        self.ids.add(device_id)
    def is_trusted(self, device_id):
        return device_id in self.ids


class PairingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        state = Path(self.tmp.name)
        daemon.STATE_DIR = state
        daemon.PAIRING_FILE = state / "pairing-invitation.json"
        daemon.PAIRING_REFRESH_FILE = state / "pairing-refresh.request"
        daemon.trust_store = MemoryTrustStore()
        daemon.PAIRING_PENDING.clear()
        daemon.PAIRING_TOKEN = "test-token-" + "x" * 40
        daemon.PAIRING_TOKEN_CREATED_AT = daemon.time.time()

    def tearDown(self):
        self.tmp.cleanup()

    def test_expired_token_rejected(self):
        daemon.PAIRING_TOKEN_CREATED_AT = daemon.time.time() - daemon.PAIRING_TOKEN_TTL_SECONDS - 1
        replies = []
        daemon.handle_pair_request({"deviceId": "phone-1", "pairingToken": daemon.PAIRING_TOKEN}, lambda m: replies.append(m) or True)
        self.assertFalse(replies[-1]["accepted"])
        self.assertFalse(daemon.trust_store.is_trusted("phone-1"))

    def test_token_is_single_use_and_trust_waits_for_confirmation(self):
        token = daemon.PAIRING_TOKEN
        replies = []
        daemon.handle_pair_request({"deviceId": "phone-1", "deviceName": "Test Phone", "pairingToken": token}, lambda m: replies.append(m) or True)
        response = replies[-1]
        self.assertTrue(response["accepted"])
        self.assertFalse(daemon.trust_store.is_trusted("phone-1"))
        replay = []
        daemon.handle_pair_request({"deviceId": "phone-2", "pairingToken": token}, lambda m: replay.append(m) or True)
        self.assertFalse(replay[-1]["accepted"])
        completed = []
        daemon.handle_pair_confirm({"deviceId": "phone-1", "pairingSessionId": response["pairingSessionId"]}, lambda m: completed.append(m) or True)
        self.assertTrue(completed[-1]["accepted"])
        self.assertTrue(daemon.trust_store.is_trusted("phone-1"))

    def test_confirmation_cannot_be_replayed(self):
        replies = []
        daemon.handle_pair_request({"deviceId": "phone-1", "pairingToken": daemon.PAIRING_TOKEN}, lambda m: replies.append(m) or True)
        sid = replies[-1]["pairingSessionId"]
        first, second = [], []
        confirm = {"deviceId": "phone-1", "pairingSessionId": sid}
        daemon.handle_pair_confirm(confirm, lambda m: first.append(m) or True)
        daemon.handle_pair_confirm(confirm, lambda m: second.append(m) or True)
        self.assertTrue(first[-1]["accepted"])
        self.assertFalse(second[-1]["accepted"])

    def test_invitation_can_refresh_without_daemon_restart(self):
        daemon._get_local_lan_ip = lambda: "192.168.50.10"
        old_token = daemon.PAIRING_TOKEN
        self.assertTrue(daemon.refresh_pairing_invitation())
        self.assertNotEqual(old_token, daemon.PAIRING_TOKEN)
        invitation = __import__("json").loads(daemon.PAIRING_FILE.read_text())
        self.assertEqual(invitation["host"], "192.168.50.10")
        self.assertEqual(invitation["token"], daemon.PAIRING_TOKEN)

    def test_linux_trust_store_persists_across_instances(self):
        daemon.TRUST_FILE = Path(self.tmp.name) / "trusted-devices.json"
        first = daemon.TrustStore()
        first.trust("phone-persistent")
        second = daemon.TrustStore()
        self.assertTrue(second.is_trusted("phone-persistent"))

    def test_response_delivery_failure_does_not_save_trust(self):
        daemon.handle_pair_request({"deviceId": "phone-1", "pairingToken": daemon.PAIRING_TOKEN}, lambda _m: False)
        self.assertFalse(daemon.trust_store.is_trusted("phone-1"))
        self.assertEqual(daemon.PAIRING_PENDING, {})


if __name__ == "__main__":
    unittest.main()
