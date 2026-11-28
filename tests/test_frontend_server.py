import os
import socketserver
import sys
import unittest


ROOT = os.path.dirname(os.path.dirname(__file__))
sys.path.insert(0, ROOT)

from frontend.server import ReusableTCPServer


class FrontendServerTests(unittest.TestCase):
    def test_frontend_server_handles_requests_concurrently(self):
        self.assertTrue(issubclass(ReusableTCPServer, socketserver.ThreadingMixIn))
        self.assertTrue(getattr(ReusableTCPServer, "daemon_threads", False))


if __name__ == "__main__":
    unittest.main()
