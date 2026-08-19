import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from sync_backend import SyncConfig, sync_payload


class ExistingLockSFTP:
    """Minimal SFTP double representing a lock owned by another device."""

    def __init__(self):
        self.rmdir_calls = []
        self.closed = False

    def stat(self, path):
        if path in {"sync", "sync/.dayblock.lock"}:
            return SimpleNamespace(st_mtime=time.time())
        raise OSError(path)

    def mkdir(self, path):
        if path == "sync/.dayblock.lock":
            raise OSError("already exists")
        raise AssertionError(f"unexpected mkdir: {path}")

    def rmdir(self, path):
        self.rmdir_calls.append(path)

    def close(self):
        self.closed = True


class FakeSSHClient:
    instances = []

    def __init__(self):
        self.closed = False
        self.sftp = ExistingLockSFTP()
        type(self).instances.append(self)

    def load_system_host_keys(self):
        pass

    def load_host_keys(self, _path):
        pass

    def set_missing_host_key_policy(self, _policy):
        pass

    def connect(self, **_kwargs):
        pass

    def save_host_keys(self, _path):
        pass

    def open_sftp(self):
        return self.sftp

    def close(self):
        self.closed = True


def fake_paramiko(client_type):
    return SimpleNamespace(SSHClient=client_type, AutoAddPolicy=lambda: object())


class SSHSyncCleanupTest(unittest.TestCase):
    def setUp(self):
        FakeSSHClient.instances.clear()

    def test_timeout_does_not_remove_another_devices_lock(self):
        with TemporaryDirectory() as temporary, patch.dict(sys.modules, {"paramiko": fake_paramiko(FakeSSHClient)}), patch(
            "sync_backend.time.sleep", return_value=None
        ):
            with self.assertRaises(TimeoutError):
                sync_payload(
                    {},
                    SyncConfig(host="server", username="user", remote_folder="sync"),
                    "",
                    Path(temporary) / "known_hosts",
                )

        client = FakeSSHClient.instances[-1]
        self.assertEqual(client.sftp.rmdir_calls, [])
        self.assertTrue(client.sftp.closed)
        self.assertTrue(client.closed)

    def test_open_sftp_failure_still_closes_ssh_client(self):
        class OpenFailureClient(FakeSSHClient):
            instances = []

            def open_sftp(self):
                raise OSError("SFTP subsystem unavailable")

        with TemporaryDirectory() as temporary, patch.dict(sys.modules, {"paramiko": fake_paramiko(OpenFailureClient)}):
            with self.assertRaises(OSError):
                sync_payload(
                    {},
                    SyncConfig(host="server", username="user", remote_folder="sync"),
                    "",
                    Path(temporary) / "known_hosts",
                )

        self.assertTrue(OpenFailureClient.instances[-1].closed)

    def test_successful_lock_is_released_by_its_owner(self):
        class EmptyRemoteSFTP(ExistingLockSFTP):
            def open(self, _path, _mode):
                raise OSError("remote payload does not exist")

        class SuccessfulClient(FakeSSHClient):
            instances = []

            def __init__(self):
                super().__init__()
                self.sftp = EmptyRemoteSFTP()

        patches = (
            patch("sync_backend._ensure_remote_dir", return_value="sync"),
            patch("sync_backend._acquire_lock", return_value=None),
            patch("sync_backend._replace_remote_file"),
            patch("sync_backend._write_remote_markdown_mirror"),
            patch("sync_backend._write_remote_workflow_mirror"),
        )
        with TemporaryDirectory() as temporary, patch.dict(sys.modules, {"paramiko": fake_paramiko(SuccessfulClient)}):
            with patches[0], patches[1], patches[2], patches[3], patches[4]:
                sync_payload(
                    {},
                    SyncConfig(host="server", username="user", remote_folder="sync"),
                    "",
                    Path(temporary) / "known_hosts",
                )

        client = SuccessfulClient.instances[-1]
        self.assertEqual(client.sftp.rmdir_calls, ["sync/.dayblock.lock"])
        self.assertTrue(client.sftp.closed)
        self.assertTrue(client.closed)


if __name__ == "__main__":
    unittest.main()
