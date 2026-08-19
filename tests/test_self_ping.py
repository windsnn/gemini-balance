import os
import sys
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

os.environ["DATABASE_TYPE"] = "sqlite"
os.environ["SQLITE_DATABASE"] = "test_db"

# Mock optional/database dependencies if not installed in local runner environment
if "databases" not in sys.modules:
    sys.modules["databases"] = MagicMock()

from fastapi import FastAPI
from starlette.testclient import TestClient

from app.config.config import Settings
from app.router.routes import setup_health_routes, setup_page_routes
from app.scheduler.scheduled_tasks import self_ping_task


class TestSelfPingAndHealth(unittest.IsolatedAsyncioTestCase):
    """Test cases for self-ping task and health endpoint"""

    def setUp(self):
        self.app = FastAPI()
        setup_health_routes(self.app)
        setup_page_routes(self.app)
        self.client = TestClient(self.app)

    def test_health_check_get_and_head(self):
        """Test that /health responds to both GET and HEAD requests"""
        get_resp = self.client.get("/health")
        self.assertEqual(get_resp.status_code, 200)
        self.assertEqual(get_resp.json(), {"status": "healthy"})

        head_resp = self.client.head("/health")
        self.assertEqual(head_resp.status_code, 200)

    def test_root_head(self):
        """Test that / responds to HEAD request with 200"""
        head_resp = self.client.head("/")
        self.assertEqual(head_resp.status_code, 200)

    def test_settings_target_url_fallback(self):
        """Test URL resolution from settings and RENDER_EXTERNAL_URL"""
        s = Settings(
            DATABASE_TYPE="sqlite",
            SQLITE_DATABASE="test_db",
            SELF_PING_URL="https://mycustomdomain.com/health",
        )
        self.assertEqual(s.get_self_ping_target_url(), "https://mycustomdomain.com/health")

        with patch.dict("os.environ", {"RENDER_EXTERNAL_URL": "gemini-balance-test.onrender.com"}):
            s_empty = Settings(
                DATABASE_TYPE="sqlite",
                SQLITE_DATABASE="test_db",
                SELF_PING_URL="",
            )
            self.assertEqual(
                s_empty.get_self_ping_target_url(),
                "https://gemini-balance-test.onrender.com/health",
            )

    @patch("app.scheduler.scheduled_tasks.settings")
    @patch("httpx.AsyncClient")
    async def test_self_ping_task_executes(self, mock_client_cls, mock_settings):
        """Test self_ping_task performs HEAD request to target url"""
        mock_settings.get_self_ping_target_url.return_value = "https://test.onrender.com/health"
        mock_client = AsyncMock()
        mock_client_cls.return_value.__aenter__.return_value = mock_client
        mock_resp = AsyncMock()
        mock_resp.status_code = 200
        mock_client.head.return_value = mock_resp

        await self_ping_task()
        mock_client.head.assert_called_once_with(
            "https://test.onrender.com/health",
            headers={"User-Agent": "Gemini-Balance-KeepAlive/1.0"},
        )


if __name__ == "__main__":
    unittest.main()

