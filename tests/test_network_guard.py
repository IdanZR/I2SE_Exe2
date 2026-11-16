"""Unit tests for NetworkGuard (Classroom Hotspot Subnet Verification)."""

import unittest

from app.network_guard import NetworkAccessError, NetworkGuard


class TestNetworkGuard(unittest.TestCase):
    def setUp(self) -> None:
        self.guard = NetworkGuard()

    def test_accepts_windows_hotspot_subnet(self) -> None:
        self.assertTrue(self.guard.is_classroom_network("192.168.137.1"))
        self.assertTrue(self.guard.is_classroom_network("192.168.137.45"))
        self.assertTrue(
            self.guard.verify_attendance_access("192.168.137.45", network_mode="auto")
        )

    def test_accepts_local_classroom_lan_and_localhost(self) -> None:
        self.assertTrue(self.guard.is_classroom_network("192.168.1.105"))
        self.assertTrue(self.guard.is_classroom_network("127.0.0.1"))
        self.assertTrue(self.guard.is_classroom_network("::1"))

    def test_rejects_external_home_or_cafeteria_public_ip(self) -> None:
        self.assertFalse(self.guard.is_classroom_network("84.108.22.91"))
        self.assertFalse(self.guard.is_classroom_network("8.8.8.8"))
        with self.assertRaises(NetworkAccessError):
            self.guard.verify_attendance_access("84.108.22.91", network_mode="auto")

    def test_explicit_remote_mode_blocks_even_on_localhost_demo(self) -> None:
        with self.assertRaises(NetworkAccessError):
            self.guard.verify_attendance_access("127.0.0.1", network_mode="remote")


if __name__ == "__main__":
    unittest.main()
