"""Realtime collaboration tests: server/client sync, broadcasts, conflicts."""

import threading
import time
import unittest

from excel_clone.collab import CollabServer, CollabClient
from excel_clone.model import Workbook


def wait_until(predicate, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


class CollabTests(unittest.TestCase):
    def setUp(self):
        self.server = CollabServer(Workbook(), host="127.0.0.1", port=0)
        self.server.start()
        self.addCleanup(self.server.stop)

    def make_client(self, cid):
        client = CollabClient("127.0.0.1", self.server.port, cid)
        client.connect()
        self.addCleanup(client.disconnect)
        return client

    def test_welcome_snapshot(self):
        self.server.workbook.active.set_by_name("A1", 1)
        self.server.workbook.recalc()
        client = self.make_client("c1")
        self.assertTrue(wait_until(lambda: client.workbook is not None))
        self.assertEqual(client.workbook.active.get_value_by_name("A1"), 1)
        self.assertEqual(client.version, self.server.version)

    def test_set_applies_and_broadcasts(self):
        received = []
        c1 = self.make_client("c1")
        c2 = self.make_client("c2")
        self.assertTrue(wait_until(lambda: c1.workbook is not None and c2.workbook is not None))
        c2.on_update = lambda msg: received.append(msg)
        c1.set_cell("B2", 99)
        self.assertTrue(wait_until(
            lambda: self.server.workbook.active.get_value_by_name("B2") == 99))
        self.assertEqual(self.server.version, 1)
        self.assertTrue(wait_until(lambda: len(received) == 1))
        msg = received[0]
        self.assertEqual(msg["op"], "update")
        self.assertEqual(msg["cell"], "B2")
        self.assertEqual(msg["value"], 99)
        self.assertEqual(msg["by"], "c1")
        # c2's local workbook was updated too
        self.assertEqual(c2.workbook.active.get_value_by_name("B2"), 99)

    def test_formula_recalc_after_remote_set(self):
        self.server.workbook.active.set_by_name("A1", 1)
        self.server.workbook.active.set_by_name("A2", "=A1*2")
        self.server.workbook.recalc()
        c1 = self.make_client("c1")
        self.assertTrue(wait_until(lambda: c1.workbook is not None))
        c1.set_cell("A1", 21)
        self.assertTrue(wait_until(
            lambda: self.server.workbook.active.get_value_by_name("A2") == 42.0))
        self.assertEqual(c1.workbook.active.get_value_by_name("A2"), 42.0)

    def test_stale_version_rejected(self):
        c1 = self.make_client("c1")
        c2 = self.make_client("c2")
        self.assertTrue(wait_until(lambda: c1.workbook is not None and c2.workbook is not None))
        rejected = []
        c1.on_update = lambda msg: rejected.append(msg)
        c2.set_cell("C1", 1)
        self.assertTrue(wait_until(lambda: self.server.version == 1))
        # c1 sends with a stale version -> reject
        c1.send({"op": "set", "client_id": "c1", "cell": "C2", "value": 2, "version": 0})
        self.assertTrue(wait_until(lambda: any(m.get("op") == "reject" for m in rejected)))
        self.assertNotEqual(self.server.workbook.active.get_value_by_name("C2"), 2)

    def test_formula_value_via_client(self):
        c1 = self.make_client("c1")
        self.assertTrue(wait_until(lambda: c1.workbook is not None))
        c1.set_cell("A1", 5)
        c1.set_cell("A2", "=A1+5")
        self.assertTrue(wait_until(
            lambda: c1.workbook.active.get_value_by_name("A2") == 10.0))

    def test_two_clients_concurrent_sets(self):
        c1 = self.make_client("c1")
        c2 = self.make_client("c2")
        self.assertTrue(wait_until(lambda: c1.workbook is not None and c2.workbook is not None))
        c1.set_cell("A1", 1)
        c2.set_cell("B1", 2)
        self.assertTrue(wait_until(
            lambda: self.server.workbook.active.get_value_by_name("A1") == 1
            and self.server.workbook.active.get_value_by_name("B1") == 2))
        self.assertEqual(self.server.version, 2)

    def test_ping_pong(self):
        c1 = self.make_client("c1")
        responses = []
        c1.on_update = lambda m: responses.append(m)
        c1.send({"op": "ping"})
        self.assertTrue(wait_until(lambda: any(m.get("op") == "pong" for m in responses)))

    def test_bad_json_gets_error(self):
        import socket as socket_mod
        sock = socket_mod.create_connection(("127.0.0.1", self.server.port))
        sock.sendall(b"{not json}\n")
        sock.settimeout(3)
        data = sock.recv(4096).decode()
        sock.close()
        self.assertIn("error", data)

    def test_client_count(self):
        c1 = self.make_client("c1")
        c2 = self.make_client("c2")
        self.assertTrue(wait_until(lambda: self.server.client_count == 2))
        c1.disconnect()
        self.assertTrue(wait_until(lambda: self.server.client_count == 1))


if __name__ == "__main__":
    unittest.main()
