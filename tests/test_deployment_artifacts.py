import os
import unittest


ROOT = os.path.dirname(os.path.dirname(__file__))


class DeploymentArtifactTests(unittest.TestCase):
    def _read(self, *parts):
        with open(os.path.join(ROOT, *parts), "r", encoding="utf-8") as f:
            return f.read()

    def test_wsgi_and_gunicorn_deployment_are_declared(self):
        wsgi = self._read("backend", "wsgi.py")
        gunicorn_conf = self._read("deploy", "gunicorn.conf.py")
        requirements = self._read("requirements.txt")

        self.assertIn("create_app", wsgi)
        self.assertIn("application", wsgi)
        self.assertIn("0.0.0.0:3201", gunicorn_conf)
        self.assertIn("workers", gunicorn_conf)
        self.assertIn("gunicorn>=", requirements)

    def test_static_frontend_and_process_artifacts_exist(self):
        nginx = self._read("deploy", "nginx", "pageindex.conf")
        systemd = self._read("deploy", "systemd", "pageindex-backend.service")
        logrotate = self._read("deploy", "logrotate", "pageindex")
        healthcheck = self._read("deploy", "healthcheck.sh")

        self.assertIn("root /home/pyt/demo-cqh/frontend", nginx)
        self.assertIn("proxy_pass http://127.0.0.1:3201", nginx)
        self.assertIn("gunicorn", systemd)
        self.assertIn("logs/backend.log", systemd)
        self.assertIn("rotate 14", logrotate)
        self.assertIn("/api/health", healthcheck)
        self.assertTrue(os.access(os.path.join(ROOT, "deploy", "healthcheck.sh"), os.X_OK))

    def test_container_deployment_is_declared(self):
        dockerfile = self._read("Dockerfile")
        compose = self._read("docker-compose.yml")
        deployment_doc = self._read("DEPLOYMENT.md")

        self.assertIn("python:3.12-slim", dockerfile)
        self.assertIn("backend.wsgi:application", dockerfile)
        self.assertIn("backend:", compose)
        self.assertIn("frontend:", compose)
        self.assertIn("docker compose up --build", deployment_doc)
        self.assertIn("PAGEINDEX_LOGIN_ENABLED=1", deployment_doc)
