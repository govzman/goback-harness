"""Fault injection for the sandbox manager, run inside its test container."""

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx

sys.path.insert(0, "services/sandbox-manager")
import manager


class Lifecycle(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.session = manager.Session("deadline-test", Path(temp.name), 20000, "unused", "rw")
        manager.SESSIONS[self.session.id] = self.session
        self.addCleanup(manager.SESSIONS.clear)
        self.path = f"/v0/sessions/{self.session.id}"
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=manager.app),
            base_url="http://test",
        )
        self.addAsyncCleanup(self.client.aclose)

    async def test_cancel_deadline_releases_when_cleanup_recovers(self):
        waiting = asyncio.Event()

        async def remove(_session):
            await waiting.wait()

        with (patch.object(manager, "LIFECYCLE_TIMEOUT", 0.02),
              patch.object(manager, "remove_container", remove),
              patch.object(manager, "clear_mount", AsyncMock())):
            response = await self.client.post(f"{self.path}/cancel", json={"run_id": "test-run"})
            self.assertEqual(response.status_code, 504)
            self.assertIn("test-run", self.session.cancelled)
            self.assertIsNotNone(self.session.closing)
            waiting.set()
            self.assertIsNone(await self.session.closing)
        self.assertNotIn(self.session.id, manager.SESSIONS)

    async def test_mount_timeout_marks_the_session_for_cleanup(self):
        self.session.ssh = type("SSH", (), {"close": lambda _: None})()

        async def stalled_spawn(*args, **kwargs):
            await asyncio.Event().wait()

        with (patch.object(manager, "LIFECYCLE_TIMEOUT", 0.02),
              patch.object(manager.asyncio, "create_subprocess_exec", stalled_spawn),
              patch.object(manager, "clear_mount", AsyncMock())):
            response = await self.client.post(f"{self.path}/mount")
            self.assertEqual(response.status_code, 504)
            self.assertIsNone(await self.session.closing)
        self.assertNotIn(self.session.id, manager.SESSIONS)

    async def test_release_can_retry_a_failed_unmount(self):
        clear = AsyncMock(side_effect=[TimeoutError(), None])
        with patch.object(manager, "clear_mount", clear):
            first = await self.client.delete(self.path)
            self.assertEqual(first.status_code, 504)
            self.assertIs(manager.SESSIONS[self.session.id], self.session)
            second = await self.client.delete(self.path)
            self.assertEqual(second.json(), {"v": 0, "status": "ok"})
            self.assertEqual(clear.await_count, 2)
        self.assertNotIn(self.session.id, manager.SESSIONS)

    async def test_exec_waiting_for_a_session_returns_one_timeout_result(self):
        request = {"id": "test-exec", "run_id": "test-run", "operation": {"op": "run", "command": "true"}}
        with patch.object(manager, "LIFECYCLE_TIMEOUT", 0.02):
            async with self.session.lock:
                response = await self.client.post(f"{self.path}/exec", json=request)
        self.assertEqual([json.loads(line) for line in response.text.splitlines()], [
            {"v": 0, "type": "accepted", "id": "test-exec"},
            {"v": 0, "type": "result", "id": "test-exec", "status": "timeout"},
        ])
        self.assertEqual(self.session.results, {})


if __name__ == "__main__":
    unittest.main(verbosity=2)
