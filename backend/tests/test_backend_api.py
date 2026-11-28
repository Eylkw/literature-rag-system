import json
import os
from io import BytesIO
import shutil
import sqlite3
import sys
import tempfile
import unittest

import pymupdf

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "backend"))

from app import create_app


class BackendApiTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.workspace = os.path.join(self.tmpdir, "workspace")
        self.uploads = os.path.join(self.tmpdir, "uploads")
        os.makedirs(self.workspace)
        os.makedirs(self.uploads)

        self.doc_id = "doc-1"
        self.sample_path = os.path.join(self.tmpdir, "sample.md")
        with open(self.sample_path, "w", encoding="utf-8") as f:
            f.write("# Root\n\n## Child\n人才 content\n")
        self.sample_size = os.path.getsize(self.sample_path)
        doc = {
            "id": self.doc_id,
            "type": "md",
            "path": self.sample_path,
            "doc_name": "sample",
            "doc_description": "A sample document",
            "line_count": 10,
            "structure": [
                {
                    "title": "Root",
                    "node_id": "0000",
                    "line_num": 1,
                    "text": "# Root",
                    "nodes": [
                        {
                            "title": "Child",
                            "node_id": "0001",
                            "line_num": 4,
                            "text": "## Child\n人才 content",
                            "summary": "Child summary",
                        }
                    ],
                }
            ],
        }
        with open(os.path.join(self.workspace, f"{self.doc_id}.json"), "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)
        with open(os.path.join(self.workspace, "pdf-doc.json"), "w", encoding="utf-8") as f:
            pdf_path = os.path.join(self.tmpdir, "paper.pdf")
            pdf_doc = pymupdf.open()
            pdf_doc.new_page(width=200, height=240)
            pdf_doc.save(pdf_path)
            pdf_doc.close()
            json.dump(
                {
                    "id": "pdf-doc",
                    "type": "pdf",
                    "path": pdf_path,
                    "doc_name": "paper.pdf",
                    "doc_description": "PDF document",
                    "page_count": 1,
                    "structure": [],
                    "pages": [{"page": 7, "content": "第一行\n第二行人才发展\n第三行人才培养"}],
                },
                f,
                ensure_ascii=False,
            )
        with open(os.path.join(self.workspace, "_meta.json"), "w", encoding="utf-8") as f:
            json.dump(
                {
                    self.doc_id: {
                        "type": "md",
                        "doc_name": "sample",
                        "doc_description": "A sample document",
                        "path": doc["path"],
                        "line_count": 10,
                    },
                    "pdf-doc": {
                        "type": "pdf",
                        "doc_name": "paper.pdf",
                        "doc_description": "PDF document",
                        "path": pdf_path,
                        "page_count": 1,
                    },
                    "dup-doc": {
                        "type": "md",
                        "doc_name": "duplicate.md",
                        "doc_description": "Duplicate document",
                        "path": self.sample_path,
                        "line_count": 10,
                        "file_size": self.sample_size,
                    }
                },
                f,
                ensure_ascii=False,
            )

        app = create_app(workspace=self.workspace, upload_dir=self.uploads, start_worker=False)
        self.client = app.test_client()

    def tearDown(self):
        shutil.rmtree(self.tmpdir)

    def _add_available_duplicate_pdf_doc(self):
        original_json_path = os.path.join(self.workspace, "pdf-doc.json")
        with open(original_json_path, "r", encoding="utf-8") as f:
            original_doc = json.load(f)

        duplicate_doc = dict(original_doc)
        duplicate_doc["id"] = "pdf-doc-duplicate"
        duplicate_doc["doc_name"] = "paper duplicate.pdf"
        duplicate_doc["doc_description"] = "Duplicate active PDF index"
        with open(os.path.join(self.workspace, "pdf-doc-duplicate.json"), "w", encoding="utf-8") as f:
            json.dump(duplicate_doc, f, ensure_ascii=False)

        with open(os.path.join(self.workspace, "_meta.json"), "r", encoding="utf-8") as f:
            meta = json.load(f)
        meta["pdf-doc"]["file_hash"] = "same-pdf-hash"
        meta["pdf-doc"]["file_size"] = 1234
        meta["pdf-doc-duplicate"] = {
            "type": "pdf",
            "doc_name": "paper duplicate.pdf",
            "doc_description": "Duplicate active PDF index",
            "path": original_doc["path"],
            "page_count": 1,
        }
        with open(os.path.join(self.workspace, "_meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False)

    def _configure_env(self, **values):
        previous = {key: os.environ.get(key) for key in values}
        for key, value in values.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

        def restore():
            for key, value in previous.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

        self.addCleanup(restore)

    def _write_user_store(self, users, projects):
        with open(os.path.join(self.workspace, "_users.json"), "w", encoding="utf-8") as f:
            json.dump({"users": users, "projects": projects}, f, ensure_ascii=False)

    def _set_document_project(self, doc_id, project_id, owner_user_id="system"):
        doc_path = os.path.join(self.workspace, f"{doc_id}.json")
        if os.path.exists(doc_path):
            with open(doc_path, "r", encoding="utf-8") as f:
                doc = json.load(f)
            doc["project_id"] = project_id
            doc["owner_user_id"] = owner_user_id
            doc["visibility"] = "project"
            with open(doc_path, "w", encoding="utf-8") as f:
                json.dump(doc, f, ensure_ascii=False)

        meta_path = os.path.join(self.workspace, "_meta.json")
        with open(meta_path, "r", encoding="utf-8") as f:
            meta = json.load(f)
        if doc_id in meta:
            meta[doc_id]["project_id"] = project_id
            meta[doc_id]["owner_user_id"] = owner_user_id
            meta[doc_id]["visibility"] = "project"
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False)

    def test_lists_indexed_documents(self):
        response = self.client.get("/api/documents")

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        docs = {doc["doc_id"]: doc for doc in payload["documents"]}
        self.assertEqual(docs[self.doc_id]["doc_name"], "sample")
        self.assertEqual(docs[self.doc_id]["line_count"], 10)

    def test_health_endpoint_reports_backend_ready(self):
        response = self.client.get("/api/health")

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["service"], "PageIndex Backend")

    def test_cors_allows_frontend_origin_without_wildcard(self):
        response = self.client.get("/api/health", headers={"Origin": "http://127.0.0.1:3200"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Access-Control-Allow-Origin"], "http://127.0.0.1:3200")
        self.assertNotEqual(response.headers["Access-Control-Allow-Origin"], "*")

    def test_api_token_auth_can_be_enabled_by_environment(self):
        old_token = os.environ.get("PAGEINDEX_API_TOKEN")
        os.environ["PAGEINDEX_API_TOKEN"] = "secret-token"
        try:
            app = create_app(workspace=self.workspace, upload_dir=self.uploads, start_worker=False)
            client = app.test_client()

            health = client.get("/api/health")
            self.assertEqual(health.status_code, 200)

            unauthorized = client.get("/api/documents")
            self.assertEqual(unauthorized.status_code, 401)

            authorized = client.get("/api/documents", headers={"Authorization": "Bearer secret-token"})
            self.assertEqual(authorized.status_code, 200)
        finally:
            if old_token is None:
                os.environ.pop("PAGEINDEX_API_TOKEN", None)
            else:
                os.environ["PAGEINDEX_API_TOKEN"] = old_token

    def test_login_enabled_requires_session_and_returns_identity(self):
        self._configure_env(
            PAGEINDEX_LOGIN_ENABLED="1",
            PAGEINDEX_ADMIN_USER="admin",
            PAGEINDEX_ADMIN_PASSWORD="secret-password",
            PAGEINDEX_ADMIN_PROJECTS="default,project-a",
            PAGEINDEX_API_TOKEN=None,
        )
        app = create_app(workspace=self.workspace, upload_dir=self.uploads, start_worker=False)
        client = app.test_client()

        health = client.get("/api/health")
        self.assertEqual(health.status_code, 200)

        unauthorized = client.get("/api/documents")
        self.assertEqual(unauthorized.status_code, 401)
        self.assertIn("未登录", unauthorized.get_json()["error"])

        rejected = client.post("/api/login", json={"username": "admin", "password": "bad"})
        self.assertEqual(rejected.status_code, 401)

        login = client.post(
            "/api/login",
            json={"username": "admin", "password": "secret-password", "project_id": "project-a"},
        )
        self.assertEqual(login.status_code, 200)
        payload = login.get_json()
        token = payload["token"]
        self.assertEqual(payload["identity"]["username"], "admin")
        self.assertEqual(payload["active_project_id"], "project-a")
        self.assertTrue(payload["login_enabled"])

        me = client.get("/api/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.get_json()["identity"]["auth_type"], "session")

        authorized = client.get("/api/documents", headers={"X-Session-Token": token})
        self.assertEqual(authorized.status_code, 200)

    def test_login_project_scope_filters_documents_and_blocks_direct_access(self):
        self._set_document_project(self.doc_id, "project-a", owner_user_id="alice")
        self._set_document_project("pdf-doc", "project-b", owner_user_id="bob")
        self._write_user_store(
            users=[
                {
                    "user_id": "alice",
                    "username": "alice",
                    "password": "alice-password",
                    "role": "member",
                    "project_ids": ["project-a"],
                    "default_project_id": "project-a",
                },
                {
                    "user_id": "bob",
                    "username": "bob",
                    "password": "bob-password",
                    "role": "member",
                    "project_ids": ["project-b"],
                    "default_project_id": "project-b",
                },
            ],
            projects=[
                {"project_id": "project-a", "name": "项目 A"},
                {"project_id": "project-b", "name": "项目 B"},
            ],
        )
        self._configure_env(PAGEINDEX_LOGIN_ENABLED="1", PAGEINDEX_API_TOKEN=None)
        app = create_app(workspace=self.workspace, upload_dir=self.uploads, start_worker=False)
        client = app.test_client()

        alice_login = client.post("/api/login", json={"username": "alice", "password": "alice-password"})
        self.assertEqual(alice_login.status_code, 200)
        alice_token = alice_login.get_json()["token"]
        alice_headers = {"X-Session-Token": alice_token}

        listed = client.get("/api/documents", headers=alice_headers)
        self.assertEqual(listed.status_code, 200)
        self.assertEqual([doc["doc_id"] for doc in listed.get_json()["documents"]], [self.doc_id])

        forbidden_detail = client.get("/api/documents/pdf-doc", headers=alice_headers)
        self.assertEqual(forbidden_detail.status_code, 403)

        forbidden_retrieve = client.post(
            "/api/retrieve",
            json={"doc_id": "pdf-doc", "pages": "7"},
            headers=alice_headers,
        )
        self.assertEqual(forbidden_retrieve.status_code, 403)

        forbidden_project = client.get(
            "/api/documents",
            headers={"X-Session-Token": alice_token, "X-Project-ID": "project-b"},
        )
        self.assertEqual(forbidden_project.status_code, 403)

        bob_login = client.post("/api/login", json={"username": "bob", "password": "bob-password"})
        self.assertEqual(bob_login.status_code, 200)
        bob_docs = client.get("/api/documents", headers={"X-Session-Token": bob_login.get_json()["token"]})
        self.assertEqual(bob_docs.status_code, 200)
        bob_doc_ids = {doc["doc_id"] for doc in bob_docs.get_json()["documents"]}
        self.assertEqual(bob_doc_ids, {"pdf-doc"})

    def test_batch_upload_records_session_project_on_jobs(self):
        self._set_document_project(self.doc_id, "project-b", owner_user_id="bob")
        self._set_document_project("pdf-doc", "project-b", owner_user_id="bob")
        self._set_document_project("dup-doc", "project-b", owner_user_id="bob")
        self._write_user_store(
            users=[
                {
                    "user_id": "alice",
                    "username": "alice",
                    "password": "alice-password",
                    "role": "member",
                    "project_ids": ["project-a"],
                    "default_project_id": "project-a",
                }
            ],
            projects=[{"project_id": "project-a", "name": "项目 A"}],
        )
        self._configure_env(PAGEINDEX_LOGIN_ENABLED="1", PAGEINDEX_API_TOKEN=None)
        app = create_app(workspace=self.workspace, upload_dir=self.uploads, start_worker=False)
        client = app.test_client()
        login = client.post("/api/login", json={"username": "alice", "password": "alice-password"})
        token = login.get_json()["token"]

        response = client.post(
            "/api/batch-upload",
            data={"files": (BytesIO(b"# Project A\n\nnew content"), "project-a.md")},
            headers={"X-Session-Token": token},
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 200)
        job = response.get_json()["jobs"][0]
        self.assertEqual(job["status"], "queued")
        self.assertEqual(job["project_id"], "project-a")
        self.assertEqual(job["owner_user_id"], "alice")

        listed_jobs = client.get("/api/jobs", headers={"X-Session-Token": token}).get_json()["jobs"]
        self.assertEqual([listed_jobs[0]["job_id"]], [job["job_id"]])

    def test_documents_default_hides_active_duplicate_indexes(self):
        self._add_available_duplicate_pdf_doc()

        response = self.client.get("/api/documents")

        self.assertEqual(response.status_code, 200)
        doc_ids = {doc["doc_id"] for doc in response.get_json()["documents"]}
        self.assertIn("pdf-doc", doc_ids)
        self.assertNotIn("pdf-doc-duplicate", doc_ids)

        raw_response = self.client.get("/api/documents?include_duplicates=1")
        raw_doc_ids = {doc["doc_id"] for doc in raw_response.get_json()["documents"]}
        self.assertIn("pdf-doc", raw_doc_ids)
        self.assertIn("pdf-doc-duplicate", raw_doc_ids)

    def test_returns_document_detail_with_structure(self):
        response = self.client.get(f"/api/documents/{self.doc_id}")

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["meta"]["doc_id"], self.doc_id)
        self.assertEqual(payload["structure"][0]["title"], "Root")

    def test_metadata_database_is_created_from_json_meta(self):
        db_path = os.path.join(self.workspace, "_metadata.db")

        self.assertTrue(os.path.exists(db_path))
        with sqlite3.connect(db_path) as conn:
            row = conn.execute(
                "SELECT doc_name, line_count, available FROM documents WHERE doc_id = ?",
                (self.doc_id,),
            ).fetchone()

        self.assertIsNotNone(row)
        self.assertEqual(row[0], "sample")
        self.assertEqual(row[1], 10)
        self.assertEqual(row[2], 1)

    def test_existing_document_file_is_migrated_to_controlled_storage(self):
        response = self.client.get(f"/api/documents/{self.doc_id}")

        self.assertEqual(response.status_code, 200)
        meta = response.get_json()["meta"]
        self.assertEqual(meta["storage_backend"], "controlled_directory")
        self.assertEqual(meta["storage_status"], "available")
        self.assertEqual(meta["source_path"], self.sample_path)
        self.assertEqual(meta["original_filename"], "sample.md")
        self.assertTrue(meta["managed_file_path"].startswith(os.path.join(self.workspace, "_files")))
        self.assertTrue(os.path.exists(meta["managed_file_path"]))
        self.assertEqual(meta["path"], meta["managed_file_path"])

        with open(os.path.join(self.workspace, f"{self.doc_id}.json"), "r", encoding="utf-8") as f:
            doc = json.load(f)
        self.assertEqual(doc["path"], meta["managed_file_path"])
        self.assertEqual(doc["source_path"], self.sample_path)

    def test_index_json_has_status_and_schema_version_fields(self):
        response = self.client.get(f"/api/documents/{self.doc_id}")

        self.assertEqual(response.status_code, 200)
        meta = response.get_json()["meta"]
        self.assertEqual(meta["index_schema_version"], 1)
        self.assertEqual(meta["index_version"], 1)
        self.assertEqual(meta["index_status"], "ready")
        self.assertEqual(meta["index_status_label"], "索引可用")
        self.assertTrue(meta["indexed_at"])

        with open(os.path.join(self.workspace, f"{self.doc_id}.json"), "r", encoding="utf-8") as f:
            doc = json.load(f)
        self.assertEqual(doc["index_status"], "ready")
        self.assertEqual(doc["index_schema_version"], 1)

    def test_updates_document_business_metadata_in_sqlite_and_json(self):
        response = self.client.post(
            f"/api/documents/{self.doc_id}/metadata",
            json={
                "doc_name": "企业知识库样本",
                "doc_description": "用于验证元数据更新",
                "source": "内网研究库",
                "tags": "政策, AI，知识库, AI",
                "uploader": "cqh",
                "business_category": "研究报告",
                "business_status": "已复核",
            },
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()["meta"]
        self.assertEqual(payload["doc_name"], "企业知识库样本")
        self.assertEqual(payload["source"], "内网研究库")
        self.assertEqual(payload["tags"], ["政策", "AI", "知识库"])
        self.assertEqual(payload["business_category"], "研究报告")

        detail = self.client.get(f"/api/documents/{self.doc_id}").get_json()["meta"]
        self.assertEqual(detail["doc_name"], "企业知识库样本")
        self.assertEqual(detail["doc_description"], "用于验证元数据更新")
        self.assertEqual(detail["tags"], ["政策", "AI", "知识库"])
        self.assertEqual(detail["metadata_store"], "sqlite")

        with open(os.path.join(self.workspace, "_meta.json"), "r", encoding="utf-8") as f:
            meta = json.load(f)
        self.assertEqual(meta[self.doc_id]["business_status"], "已复核")
        self.assertEqual(meta[self.doc_id]["tags"], ["政策", "AI", "知识库"])

        with sqlite3.connect(os.path.join(self.workspace, "_metadata.db")) as conn:
            row = conn.execute(
                "SELECT doc_name, source, tags, uploader FROM documents WHERE doc_id = ?",
                (self.doc_id,),
            ).fetchone()
        self.assertEqual(row[0], "企业知识库样本")
        self.assertEqual(row[1], "内网研究库")
        self.assertEqual(json.loads(row[2]), ["政策", "AI", "知识库"])
        self.assertEqual(row[3], "cqh")

        second_app = create_app(workspace=self.workspace, upload_dir=self.uploads, start_worker=False)
        second_detail = second_app.test_client().get(f"/api/documents/{self.doc_id}").get_json()["meta"]
        self.assertEqual(second_detail["business_status"], "已复核")
        self.assertEqual(second_detail["tags"], ["政策", "AI", "知识库"])

    def test_rejects_nested_metadata_tags(self):
        response = self.client.post(
            f"/api/documents/{self.doc_id}/metadata",
            json={"tags": [{"bad": "value"}]},
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("标签只能是文本", response.get_json()["error"])

    def test_document_detail_includes_index_coverage_summary(self):
        pdf_path = os.path.join(self.workspace, "pdf-doc.json")
        with open(pdf_path, "r", encoding="utf-8") as f:
            doc = json.load(f)
        doc["page_count"] = 3
        doc["pages"] = [
            {"page": 1, "content": "第一页有可检索文本"},
            {"page": 2, "content": ""},
        ]
        with open(pdf_path, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)

        response = self.client.get("/api/documents/pdf-doc")

        self.assertEqual(response.status_code, 200)
        coverage = response.get_json()["meta"]["index_coverage"]
        self.assertEqual(coverage["page_count"], 3)
        self.assertEqual(coverage["searchable_pages"], 1)
        self.assertEqual(coverage["empty_pages"], 2)
        self.assertIn("可检索文本页 1/3", coverage["coverage_statement"])

    def test_retrieve_rejects_non_page_range_query(self):
        response = self.client.post(
            "/api/retrieve",
            json={"doc_id": self.doc_id, "pages": "人才"},
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("请输入页码或行号", response.get_json()["error"])

    def test_retrieve_missing_document_returns_chinese_error(self):
        response = self.client.post(
            "/api/retrieve",
            json={"doc_id": "missing-doc", "pages": "1"},
        )

        self.assertEqual(response.status_code, 400)
        error = response.get_json()["error"]
        self.assertIn("文献不存在", error)
        self.assertNotIn("not found", error.lower())

    def test_pdf_page_image_returns_png(self):
        response = self.client.get("/api/documents/pdf-doc/pages/1/image")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Content-Type"], "image/png")
        self.assertTrue(response.data.startswith(b"\x89PNG"))

    def test_pdf_page_highlights_returns_text_layer_coordinates(self):
        pdf_path = os.path.join(self.tmpdir, "highlight.pdf")
        pdf_doc = pymupdf.open()
        page = pdf_doc.new_page(width=300, height=240)
        page.insert_text((72, 96), "deployment data platform", fontsize=12)
        pdf_doc.save(pdf_path)
        pdf_doc.close()

        doc = {
            "id": "highlight-doc",
            "type": "pdf",
            "path": pdf_path,
            "doc_name": "highlight.pdf",
            "doc_description": "Text layer PDF",
            "page_count": 1,
            "structure": [],
            "pages": [{"page": 1, "content": "deployment data platform"}],
        }
        with open(os.path.join(self.workspace, "highlight-doc.json"), "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)
        with open(os.path.join(self.workspace, "_meta.json"), "r", encoding="utf-8") as f:
            meta = json.load(f)
        meta["highlight-doc"] = {
            "type": "pdf",
            "doc_name": "highlight.pdf",
            "doc_description": "Text layer PDF",
            "path": pdf_path,
            "page_count": 1,
        }
        with open(os.path.join(self.workspace, "_meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False)

        response = self.client.get("/api/documents/highlight-doc/pages/1/highlights?keyword=data")

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertTrue(payload["available"])
        self.assertEqual(payload["coordinate_source"], "pdf_text_layer")
        self.assertGreaterEqual(len(payload["rects"]), 1)
        rect = payload["rects"][0]
        for key in ("x", "y", "width", "height"):
            self.assertGreater(rect[key], 0)
            self.assertLessEqual(rect[key], 1)

    def test_pdf_page_highlights_can_select_clicked_occurrence(self):
        pdf_path = os.path.join(self.tmpdir, "multi-highlight.pdf")
        pdf_doc = pymupdf.open()
        page = pdf_doc.new_page(width=300, height=240)
        page.insert_text((72, 80), "deployment first", fontsize=12)
        page.insert_text((72, 140), "deployment second", fontsize=12)
        pdf_doc.save(pdf_path)
        pdf_doc.close()

        doc = {
            "id": "multi-highlight-doc",
            "type": "pdf",
            "path": pdf_path,
            "doc_name": "multi-highlight.pdf",
            "doc_description": "Text layer PDF",
            "page_count": 1,
            "structure": [],
            "pages": [{"page": 1, "content": "deployment first\ndeployment second"}],
        }
        with open(os.path.join(self.workspace, "multi-highlight-doc.json"), "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)

        search_response = self.client.post(
            "/api/keyword-search",
            json={"doc_id": "multi-highlight-doc", "keyword": "deployment"},
        )
        search_payload = search_response.get_json()
        self.assertEqual(
            [item.get("page_match_index") for item in search_payload["results"]],
            [1, 2],
        )

        first_response = self.client.get(
            "/api/documents/multi-highlight-doc/pages/1/highlights?keyword=deployment&occurrence=1"
        )
        second_response = self.client.get(
            "/api/documents/multi-highlight-doc/pages/1/highlights?keyword=deployment&occurrence=2"
        )

        first_payload = first_response.get_json()
        second_payload = second_response.get_json()
        self.assertEqual(len(first_payload["rects"]), 1)
        self.assertEqual(len(second_payload["rects"]), 1)
        self.assertLess(first_payload["rects"][0]["y"], second_payload["rects"][0]["y"])
        self.assertEqual(second_payload["selected_occurrence"], 2)

    def test_pdf_page_highlights_explains_missing_coordinates(self):
        response = self.client.get("/api/documents/pdf-doc/pages/1/highlights?keyword=人才")

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertFalse(payload["available"])
        self.assertEqual(payload["rects"], [])
        self.assertIn("暂未获取到原图坐标高亮", payload["reason"])

    def test_keyword_search_returns_ordered_matches_with_location(self):
        response = self.client.post(
            "/api/keyword-search",
            json={"doc_id": self.doc_id, "keyword": "人才"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["keyword"], "人才")
        self.assertEqual(payload["results"][0]["index"], 1)
        self.assertEqual(payload["results"][0]["location_label"], "行 4")
        self.assertIn("人才", payload["results"][0]["snippet"])

    def test_keyword_search_for_pdf_includes_page_and_line(self):
        response = self.client.post(
            "/api/keyword-search",
            json={"doc_id": "pdf-doc", "keyword": "人才"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["results"][0]["location_label"], "第 7 页 · 第 2 行")
        self.assertEqual(payload["results"][1]["location_label"], "第 7 页 · 第 3 行")

    def test_keyword_search_matches_pdf_phrase_across_line_breaks(self):
        pdf_path = os.path.join(self.workspace, "pdf-doc.json")
        with open(pdf_path, "r", encoding="utf-8") as f:
            doc = json.load(f)
        doc["pages"] = [{"page": 7, "content": "当前\n数据量快速增长"}]
        with open(pdf_path, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)

        response = self.client.post(
            "/api/keyword-search",
            json={"doc_id": "pdf-doc", "keyword": "当前数据量"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["match_count"], 1)
        self.assertEqual(payload["results"][0]["location_label"], "第 7 页")
        self.assertEqual(payload["results"][0].get("match_type"), "normalized")
        self.assertIn("当前 数据量", payload["results"][0]["snippet"])

    def test_keyword_search_reports_total_matches_when_limited(self):
        pdf_path = os.path.join(self.workspace, "pdf-doc.json")
        with open(pdf_path, "r", encoding="utf-8") as f:
            doc = json.load(f)
        doc["pages"] = [{"page": 7, "content": "\n".join(f"第 {index} 行数据" for index in range(1, 36))}]
        with open(pdf_path, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)

        response = self.client.post(
            "/api/keyword-search",
            json={"doc_id": "pdf-doc", "keyword": "数据", "limit": 5},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload.get("match_count"), 35)
        self.assertEqual(payload["shown_match_count"], 5)
        self.assertEqual(len(payload["results"]), 5)

    def test_keyword_search_include_all_returns_every_exact_match(self):
        pdf_path = os.path.join(self.workspace, "pdf-doc.json")
        with open(pdf_path, "r", encoding="utf-8") as f:
            doc = json.load(f)
        doc["pages"] = [{"page": 7, "content": "\n".join(f"第 {index} 行数据" for index in range(1, 36))}]
        with open(pdf_path, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)

        response = self.client.post(
            "/api/keyword-search",
            json={"doc_id": "pdf-doc", "keyword": "数据", "include_all": True},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertTrue(payload["include_all"])
        self.assertTrue(payload["all_matches_returned"])
        self.assertEqual(payload["match_count"], 35)
        self.assertEqual(payload["shown_match_count"], 35)
        self.assertEqual(len(payload["results"]), 35)
        self.assertEqual(payload["evidence"]["matches"]["shown"], 35)

    def test_keyword_search_all_mode_groups_exact_matches_by_document(self):
        response = self.client.post(
            "/api/keyword-search",
            json={"mode": "all", "keyword": "人才"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["mode"], "all")
        self.assertEqual(payload["keyword"], "人才")
        self.assertEqual(payload["searched_documents"], 2)
        self.assertEqual(payload["skipped_documents"], 1)
        self.assertEqual(payload["total_documents"], 2)
        self.assertEqual(payload["total_matches"], 3)
        docs = {doc["doc_id"]: doc for doc in payload["documents"]}
        self.assertEqual(docs[self.doc_id]["results"][0]["location_label"], "行 4")
        self.assertEqual(docs["pdf-doc"]["match_count"], 2)
        self.assertEqual(docs["pdf-doc"]["results"][0]["location_label"], "第 7 页 · 第 2 行")

    def test_keyword_search_all_mode_dedupes_active_duplicate_indexes(self):
        self._add_available_duplicate_pdf_doc()

        response = self.client.post(
            "/api/keyword-search",
            json={"mode": "all", "keyword": "人才"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["searched_documents"], 2)
        self.assertEqual(payload["skipped_documents"], 1)
        self.assertEqual(payload["total_matches"], 3)
        doc_ids = {doc["doc_id"] for doc in payload["documents"]}
        self.assertIn("pdf-doc", doc_ids)
        self.assertNotIn("pdf-doc-duplicate", doc_ids)
        audit_doc_ids = {doc["doc_id"] for doc in payload["evidence"]["audit"]["documents"]}
        self.assertIn("pdf-doc", audit_doc_ids)
        self.assertNotIn("pdf-doc-duplicate", audit_doc_ids)
        self.assertEqual(payload["evidence"]["audit"]["candidate_documents"], 3)

    def test_keyword_search_all_mode_returns_credibility_evidence(self):
        response = self.client.post(
            "/api/keyword-search",
            json={"mode": "all", "keyword": "人才"},
        )

        self.assertEqual(response.status_code, 200)
        evidence = response.get_json()["evidence"]
        self.assertEqual(evidence["scope"]["searched_documents"], 2)
        self.assertEqual(evidence["scope"]["skipped_documents"], 1)
        self.assertEqual(evidence["scope"]["searched_pages"], 1)
        self.assertEqual(evidence["scope"]["searched_lines"], 10)
        self.assertEqual(evidence["matches"]["total"], 3)
        self.assertEqual(evidence["matches"]["shown"], 3)
        self.assertEqual(evidence["matches"]["source_counts"]["page"], 2)
        self.assertEqual(evidence["matches"]["source_counts"]["structure"], 1)
        self.assertIn("原文", evidence["source_labels"]["page"])
        self.assertTrue(any("已索引文本" in note for note in evidence["notes"]))

    def test_keyword_search_returns_user_facing_assurance_summary(self):
        response = self.client.post(
            "/api/keyword-search",
            json={"mode": "all", "keyword": "人才"},
        )

        self.assertEqual(response.status_code, 200)
        assurance = response.get_json()["search_assurance"]
        self.assertEqual(assurance["title"], "本次检索可信度")
        self.assertEqual(assurance["risk_level"], "warning")
        self.assertIn("已检索 2/3 篇候选文献", assurance["scope_statement"])
        self.assertIn("可检索文本页 1/1", assurance["scope_statement"])
        self.assertIn("1 篇文献没有进入本次检索", assurance["omission_risk_statement"])
        self.assertIn("已返回全部 3/3 处结果", assurance["match_return_statement"])
        self.assertIn("原文命中可通过页码、索引原文片段和原页图片复核", assurance["verification_statement"])
        self.assertTrue(any(action["key"] == "check_coverage" for action in assurance["repair_actions"]))

    def test_keyword_search_all_mode_message_explains_source_breakdown(self):
        response = self.client.post(
            "/api/keyword-search",
            json={"mode": "all", "keyword": "人才"},
        )

        self.assertEqual(response.status_code, 200)
        message = response.get_json()["message"]
        self.assertIn("原文可复核命中 2 处", message)
        self.assertIn("结构摘要线索 1 处", message)

    def test_keyword_search_evidence_includes_audit_report(self):
        response = self.client.post(
            "/api/keyword-search",
            json={"mode": "all", "keyword": "人才"},
        )

        self.assertEqual(response.status_code, 200)
        audit = response.get_json()["evidence"]["audit"]
        self.assertEqual(audit["query"], "人才")
        self.assertEqual(audit["search_type"], "keyword")
        self.assertEqual(audit["candidate_documents"], 3)
        self.assertEqual(audit["searched_documents"], 2)
        self.assertEqual(audit["skipped_documents"], 1)
        self.assertFalse(audit["document_coverage_complete"])
        self.assertEqual(audit["verifiable_matches"], 2)
        self.assertEqual(audit["structure_clues"], 1)
        self.assertEqual(audit["metadata_clues"], 0)
        self.assertTrue(audit["match_return_complete"])
        self.assertIn("存在 1 篇跳过", audit["document_coverage_statement"])
        self.assertIn("已返回全部", audit["match_return_statement"])
        audit_docs = {doc["doc_id"]: doc for doc in audit["documents"]}
        self.assertEqual(set(audit_docs), {self.doc_id, "pdf-doc", "dup-doc"})
        self.assertTrue(audit_docs[self.doc_id]["searched"])
        self.assertFalse(audit_docs[self.doc_id]["skipped"])
        self.assertEqual(audit_docs[self.doc_id]["line_count"], 10)
        self.assertEqual(audit_docs[self.doc_id]["match_count"], 1)
        self.assertEqual(audit_docs[self.doc_id]["structure_clues"], 1)
        self.assertTrue(audit_docs["pdf-doc"]["searched"])
        self.assertEqual(audit_docs["pdf-doc"]["page_count"], 1)
        self.assertEqual(audit_docs["pdf-doc"]["match_count"], 2)
        self.assertEqual(audit_docs["pdf-doc"]["verifiable_matches"], 2)
        self.assertTrue(audit_docs["dup-doc"]["skipped"])
        self.assertEqual(audit_docs["dup-doc"]["skipped_reason"], "索引文件缺失")

    def test_keyword_search_audit_includes_coverage_checklist(self):
        response = self.client.post(
            "/api/keyword-search",
            json={"mode": "all", "keyword": "人才"},
        )

        self.assertEqual(response.status_code, 200)
        audit = response.get_json()["evidence"]["audit"]
        checklist = {item["key"]: item for item in audit["coverage_checklist"]}
        self.assertEqual(checklist["searched"]["count"], 2)
        self.assertIn("已检索", checklist["searched"]["label"])
        self.assertEqual(checklist["matched"]["count"], 2)
        self.assertIn("有命中", checklist["matched"]["label"])
        self.assertEqual(checklist["skipped"]["count"], 1)
        self.assertIn("未参与检索", checklist["skipped"]["label"])
        audit_docs = {doc["doc_id"]: doc for doc in audit["documents"]}
        self.assertEqual(audit_docs[self.doc_id]["participation_status"], "matched")
        self.assertEqual(audit_docs[self.doc_id]["participation_label"], "已检索有命中")
        self.assertFalse(audit_docs[self.doc_id]["coverage_risk"])
        self.assertEqual(audit_docs["pdf-doc"]["participation_label"], "已检索有命中")
        self.assertEqual(audit_docs["dup-doc"]["participation_status"], "skipped")
        self.assertEqual(audit_docs["dup-doc"]["participation_label"], "未参与检索")
        self.assertTrue(audit_docs["dup-doc"]["coverage_risk"])
        self.assertIn("索引文件缺失", audit_docs["dup-doc"]["coverage_risk_reason"])

    def test_keyword_search_response_includes_traceable_search_id(self):
        response = self.client.post(
            "/api/keyword-search",
            json={"mode": "all", "keyword": "人才"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        evidence = payload["evidence"]
        audit = evidence["audit"]
        self.assertRegex(payload["search_id"], r"^keyword-[0-9a-f]{12}$")
        self.assertEqual(payload["search_id"], evidence["search_id"])
        self.assertEqual(payload["search_id"], audit["search_id"])
        self.assertRegex(payload["generated_at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        self.assertEqual(payload["generated_at"], evidence["generated_at"])
        self.assertEqual(payload["generated_at"], audit["generated_at"])

    def test_research_response_includes_traceable_search_id(self):
        response = self.client.post(
            "/api/research",
            json={"mode": "all", "query": "人才"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        evidence = payload["evidence"]
        self.assertRegex(payload["search_id"], r"^research-[0-9a-f]{12}$")
        self.assertEqual(payload["search_id"], evidence["search_id"])
        self.assertEqual(payload["search_id"], evidence["audit"]["search_id"])
        self.assertEqual(payload["generated_at"], evidence["generated_at"])

    def test_keyword_search_all_mode_no_hit_has_structured_diagnostic(self):
        response = self.client.post(
            "/api/keyword-search",
            json={"mode": "all", "keyword": "不存在"},
        )

        self.assertEqual(response.status_code, 200)
        audit = response.get_json()["evidence"]["audit"]
        diagnostic = audit["no_hit_diagnostic"]
        self.assertEqual(diagnostic["reason_code"], "no_match_in_indexed_text_with_skips")
        self.assertIn("为什么没有命中", diagnostic["title"])
        self.assertIn("已检索 2/3 篇", diagnostic["scope_statement"])
        self.assertIn("跳过 1 篇", diagnostic["coverage_risk_statement"])
        self.assertTrue(any("检查索引覆盖" in action for action in diagnostic["recommended_actions"]))
        self.assertTrue(any("OCR" in action or "重新索引" in action for action in diagnostic["recommended_actions"]))
        audit_docs = {doc["doc_id"]: doc for doc in audit["documents"]}
        self.assertEqual(audit_docs[self.doc_id]["participation_status"], "searched_no_hit")
        self.assertEqual(audit_docs[self.doc_id]["participation_label"], "已检索无命中")
        self.assertEqual(audit_docs["pdf-doc"]["participation_status"], "searched_no_hit")
        self.assertEqual(audit_docs["pdf-doc"]["participation_label"], "已检索无命中")
        self.assertEqual(audit_docs["dup-doc"]["participation_status"], "skipped")

    def test_keyword_search_audit_marks_truncated_match_return(self):
        pdf_path = os.path.join(self.workspace, "pdf-doc.json")
        with open(pdf_path, "r", encoding="utf-8") as f:
            doc = json.load(f)
        doc["pages"] = [{"page": 7, "content": "\n".join(f"第 {index} 行数据" for index in range(1, 36))}]
        with open(pdf_path, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)

        response = self.client.post(
            "/api/keyword-search",
            json={"doc_id": "pdf-doc", "keyword": "数据", "limit": 5},
        )

        self.assertEqual(response.status_code, 200)
        audit = response.get_json()["evidence"]["audit"]
        self.assertEqual(audit["verifiable_matches"], 35)
        self.assertEqual(audit["verifiable_shown"], 5)
        self.assertFalse(audit["match_return_complete"])
        self.assertIn("当前展示 5/35", audit["match_return_statement"])
        self.assertIn("如需查看全部命中，请继续结果内筛选", audit["match_return_hint"])

    def test_keyword_search_no_hit_explains_index_coverage(self):
        pdf_path = os.path.join(self.workspace, "pdf-doc.json")
        with open(pdf_path, "r", encoding="utf-8") as f:
            doc = json.load(f)
        doc["page_count"] = 3
        doc["pages"] = [
            {"page": 1, "content": "第一页有可检索文本"},
            {"page": 2, "content": ""},
        ]
        with open(pdf_path, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)

        response = self.client.post(
            "/api/keyword-search",
            json={"doc_id": "pdf-doc", "keyword": "不存在"},
        )

        self.assertEqual(response.status_code, 200)
        evidence = response.get_json()["evidence"]
        self.assertEqual(evidence["scope"]["searchable_pages"], 1)
        self.assertEqual(evidence["scope"]["empty_pages"], 2)
        audit = evidence["audit"]
        self.assertIn("可检索文本页 1/3", audit["index_coverage_statement"])
        self.assertIn("未命中说明", audit["no_hit_explanation"])
        self.assertIn("索引文本为空 2 页", audit["no_hit_explanation"])

    def test_keyword_search_all_matches_returned_accounts_for_document_limit(self):
        response = self.client.post(
            "/api/keyword-search",
            json={"mode": "all", "keyword": "人才", "doc_limit": 1},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["total_matches"], 3)
        self.assertEqual(len(payload["documents"]), 1)
        self.assertFalse(payload["all_matches_returned"])
        self.assertFalse(payload["evidence"]["audit"]["match_return_complete"])

    def test_keyword_search_all_mode_does_not_require_selected_document(self):
        response = self.client.post(
            "/api/keyword-search",
            json={"mode": "all", "keyword": "不存在"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["documents"], [])
        self.assertEqual(payload["total_matches"], 0)
        self.assertIn("没有找到", payload["message"])

    def test_keyword_search_all_mode_can_limit_to_research_document_ids(self):
        response = self.client.post(
            "/api/keyword-search",
            json={"mode": "all", "keyword": "人才", "doc_ids": [self.doc_id]},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload.get("scope"), "selected_documents")
        self.assertEqual(payload["searched_documents"], 1)
        self.assertEqual(payload["skipped_documents"], 0)
        self.assertEqual(payload["total_documents"], 1)
        self.assertEqual(payload["total_matches"], 1)
        self.assertEqual(payload["documents"][0]["doc_id"], self.doc_id)
        self.assertEqual(payload["documents"][0]["results"][0].get("framework"), ["Root", "Child"])

    def test_evaluation_run_reports_three_scope_credibility_checks(self):
        response = self.client.post(
            "/api/evaluation/run",
            json={"sample_size": 6},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["status"], "passed")
        self.assertGreaterEqual(payload["case_count"], 2)
        self.assertEqual(payload["passed_cases"], payload["case_count"])
        self.assertEqual(payload["failed_cases"], 0)
        self.assertIn("单文献精确检索", payload["scope_summary"]["single"]["label"])
        self.assertIn("全库检索", payload["scope_summary"]["library"]["label"])
        self.assertIn("结果内范围复检", payload["scope_summary"]["refined"]["label"])
        first_case = payload["cases"][0]
        self.assertIn("case_id", first_case)
        self.assertIn("expected", first_case)
        self.assertIn("checks", first_case)
        self.assertTrue(first_case["checks"]["single"]["passed"])
        self.assertTrue(first_case["checks"]["library"]["passed"])
        self.assertTrue(first_case["checks"]["refined"]["passed"])
        self.assertIn("metrics", payload)
        self.assertEqual(payload["metrics"]["accuracy"]["rate"], 100)
        self.assertGreaterEqual(payload["metrics"]["latency_ms"]["samples"], 1)
        self.assertIn("latency_ms", first_case)

    def test_evidence_answer_returns_only_cited_evidence(self):
        response = self.client.post(
            "/api/evidence-answer",
            json={"mode": "single", "doc_id": self.doc_id, "query": "人才", "citation_limit": 2},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertRegex(payload["answer_id"], r"^answer-[0-9a-f]{12}$")
        self.assertRegex(payload["research_search_id"], r"^answer-[0-9a-f]{12}$")
        self.assertEqual(payload["answer_status"], "answered")
        self.assertGreaterEqual(payload["citation_count"], 1)
        citation = payload["citations"][0]
        self.assertEqual(citation["doc_name"], "sample")
        self.assertEqual(citation["location_label"], "行 4")
        self.assertEqual(citation["framework"], ["Root", "Child"])
        self.assertIn("人才", citation["snippet"])
        self.assertIn("证据 E1", payload["answer"])
        self.assertIn("只来自列出的证据", payload["answer"])
        self.assertIn("citations", payload["policy"]["grounding"])

    def test_evidence_answer_refuses_without_supporting_evidence(self):
        response = self.client.post(
            "/api/evidence-answer",
            json={"mode": "all", "query": "不存在的证据问题"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["answer_status"], "insufficient_evidence")
        self.assertEqual(payload["citation_count"], 0)
        self.assertEqual(payload["citations"], [])
        self.assertIn("未找到可支持结论的证据", payload["answer"])

    def test_manual_research_evaluation_scores_recall_ranking_and_false_positive(self):
        docs = {
            "manual-page-doc": {
                "id": "manual-page-doc",
                "type": "pdf",
                "path": os.path.join(self.tmpdir, "manual-page.pdf"),
                "doc_name": "量子合规报告.pdf",
                "doc_description": "普通文献",
                "page_count": 1,
                "structure": [],
                "pages": [{"page": 1, "content": "量子合规落地需要原文证据。"}],
            },
            "manual-forbidden-doc": {
                "id": "manual-forbidden-doc",
                "type": "pdf",
                "path": os.path.join(self.tmpdir, "manual-forbidden.pdf"),
                "doc_name": "宠物报告.pdf",
                "doc_description": "不相关文献",
                "page_count": 1,
                "structure": [],
                "pages": [{"page": 1, "content": "这里没有目标词。"}],
            },
        }
        for doc_id, doc in docs.items():
            with open(os.path.join(self.workspace, f"{doc_id}.json"), "w", encoding="utf-8") as f:
                json.dump(doc, f, ensure_ascii=False)

        meta_path = os.path.join(self.workspace, "_meta.json")
        with open(meta_path, "r", encoding="utf-8") as f:
            meta = json.load(f)
        for doc_id, doc in docs.items():
            meta[doc_id] = {
                "type": doc["type"],
                "doc_name": doc["doc_name"],
                "doc_description": doc["doc_description"],
                "path": doc["path"],
                "page_count": doc["page_count"],
            }
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False)

        response = self.client.post(
            "/api/manual-research-evaluation/run",
            json={
                "cases": [
                    {
                        "case_id": "manual-test-case",
                        "query": "量子合规",
                        "expected": {
                            "doc_name_contains": "量子合规报告",
                            "max_rank": 1,
                            "required_sources": ["page"],
                            "must_include_terms": ["量子合规"],
                        },
                        "forbidden": [{"doc_name_contains": "宠物报告"}],
                        "top_k": 3,
                    }
                ]
            },
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["status"], "passed")
        self.assertEqual(payload["case_count"], 1)
        self.assertEqual(payload["applicable_cases"], 1)
        self.assertEqual(payload["passed_cases"], 1)
        self.assertEqual(payload["summary"]["accuracy"]["rate"], 100)
        self.assertEqual(payload["summary"]["recall"]["rate"], 100)
        self.assertEqual(payload["summary"]["ranking"]["rate"], 100)
        self.assertEqual(payload["summary"]["source"]["rate"], 100)
        self.assertEqual(payload["summary"]["terms"]["rate"], 100)
        self.assertEqual(payload["summary"]["false_positive"]["rate"], 100)
        self.assertGreaterEqual(payload["summary"]["latency_ms"]["samples"], 1)
        case = payload["cases"][0]
        self.assertTrue(case["checks"]["recall"]["passed"])
        self.assertTrue(case["checks"]["ranking"]["passed"])
        self.assertTrue(case["checks"]["source"]["passed"])
        self.assertTrue(case["checks"]["false_positive"]["passed"])
        self.assertEqual(case["result_summary"]["expected_rank"], 1)
        self.assertIn("latency_ms", case)
        self.assertIn("latency_ms", case["result_summary"])

    def test_acceptance_test_run_returns_traceable_fixed_sample_report(self):
        response = self.client.post(
            "/api/acceptance-test/run",
            json={"sample_size": 6},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertRegex(payload["acceptance_id"], r"^acceptance-[0-9a-f]{12}$")
        self.assertEqual(payload["title"], "固定样本可信度验收")
        self.assertIn("确定性", payload["sample_policy"]["strategy"])
        self.assertEqual(payload["summary"]["case_count"], payload["case_count"])
        self.assertEqual(payload["summary"]["passed_cases"], payload["passed_cases"])
        self.assertEqual(payload["summary"]["failed_cases"], payload["failed_cases"])
        self.assertIn("coverage_complete", payload["coverage_summary"])
        self.assertIn("acceptance_statement", payload)
        self.assertIn("manual_research_evaluation", payload)
        self.assertIn("人工标注 Research 评测", payload["manual_research_evaluation"]["title"])
        self.assertIn("metrics", payload)
        self.assertIn("fixed_sample", payload["metrics"])
        self.assertIn("manual_research", payload["metrics"])
        self.assertIn("ocr_gap", payload["metrics"])
        self.assertIn("latency_ms", payload["metrics"])
        self.assertIn("fixed_sample_accuracy_rate", payload["summary"])
        self.assertIn("manual_research_accuracy_rate", payload["summary"])
        self.assertIn("ocr_gap_rate", payload["summary"])
        self.assertIn("固定样本", payload["acceptance_statement"])
        first_case = payload["cases"][0]
        self.assertIn("acceptance_result", first_case)
        self.assertIn("failure_reason", first_case)
        self.assertEqual(first_case["acceptance_result"], "通过")
        self.assertEqual(first_case["failure_reason"], "全部检查通过")

    def test_acceptance_baseline_can_be_saved_loaded_and_replayed(self):
        create_response = self.client.post(
            "/api/acceptance-baseline",
            json={"sample_size": 4},
        )

        self.assertEqual(create_response.status_code, 200)
        created = create_response.get_json()
        self.assertTrue(created["exists"])
        self.assertRegex(created["baseline_id"], r"^baseline-[0-9a-f]{12}$")
        self.assertEqual(created["case_count"], 4)
        self.assertEqual(created["sample_size"], 4)
        self.assertIn("基准集", created["sample_policy"]["strategy"])
        self.assertTrue(os.path.exists(os.path.join(self.workspace, "_acceptance_baseline.json")))

        loaded = self.client.get("/api/acceptance-baseline").get_json()
        self.assertTrue(loaded["exists"])
        self.assertEqual(loaded["baseline_id"], created["baseline_id"])
        self.assertEqual(loaded["case_count"], created["case_count"])
        self.assertEqual(
            [case["case_id"] for case in loaded["cases"]],
            [case["case_id"] for case in created["cases"]],
        )

        replay_response = self.client.post(
            "/api/acceptance-test/run",
            json={"use_baseline": True},
        )

        self.assertEqual(replay_response.status_code, 200)
        replay = replay_response.get_json()
        self.assertTrue(replay["baseline"]["exists"])
        self.assertEqual(replay["baseline"]["baseline_id"], created["baseline_id"])
        self.assertEqual(replay["case_count"], created["case_count"])
        self.assertEqual(
            [case["case_id"] for case in replay["cases"]],
            [case["case_id"] for case in created["cases"]],
        )

    def test_index_coverage_report_exposes_library_gaps(self):
        pdf_path = os.path.join(self.workspace, "pdf-doc.json")
        with open(pdf_path, "r", encoding="utf-8") as f:
            doc = json.load(f)
        doc["page_count"] = 3
        doc["pages"] = [
            {"page": 1, "content": "第一页有可检索文本"},
            {"page": 2, "content": ""},
        ]
        with open(pdf_path, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)

        response = self.client.get("/api/index-coverage")

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        summary = payload["summary"]
        self.assertEqual(summary["total_documents"], 3)
        self.assertEqual(summary["available_documents"], 2)
        self.assertEqual(summary["unavailable_documents"], 1)
        self.assertEqual(summary["total_pages"], 3)
        self.assertEqual(summary["searchable_pages"], 1)
        self.assertEqual(summary["empty_pages"], 2)
        self.assertEqual(summary["warning_documents"], 2)
        self.assertFalse(summary["coverage_complete"])
        self.assertIn("可检索文本页 1/3", summary["coverage_statement"])
        self.assertIn("索引文本为空 2 页", summary["risk_statement"])

        docs = {doc["doc_id"]: doc for doc in payload["documents"]}
        self.assertEqual(docs["pdf-doc"]["status"], "partial")
        self.assertEqual(docs["pdf-doc"]["empty_pages"], 2)
        self.assertEqual(docs["pdf-doc"]["empty_page_numbers"], [2, 3])
        self.assertIn("第 2-3 页", docs["pdf-doc"]["empty_page_summary"])
        self.assertIn("第 2-3 页", docs["pdf-doc"]["risk_statement"])
        self.assertTrue(docs["pdf-doc"]["warning"])
        self.assertEqual(docs["dup-doc"]["status"], "unavailable")
        self.assertTrue(docs["dup-doc"]["warning"])

    def test_index_coverage_report_includes_intake_handling_policy(self):
        response = self.client.get("/api/index-coverage")

        self.assertEqual(response.status_code, 200)
        policy = response.get_json()["handling_policy"]
        keys = {item["key"] for item in policy["policies"]}
        self.assertIn("empty_pages", keys)
        self.assertIn("bad_pages", keys)
        self.assertIn("duplicate_documents", keys)
        self.assertIn("same_filename", keys)
        self.assertIn("ocr_quality", keys)

    def test_ignored_empty_pages_are_removed_from_coverage_risk(self):
        pdf_path = os.path.join(self.workspace, "pdf-doc.json")
        with open(pdf_path, "r", encoding="utf-8") as f:
            doc = json.load(f)
        doc["page_count"] = 3
        doc["pages"] = [
            {"page": 1, "content": "第一页有可检索文本"},
            {"page": 2, "content": ""},
        ]
        with open(pdf_path, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)

        response = self.client.post(
            "/api/documents/pdf-doc/ignored-empty-pages",
            json={"pages": [2, 3], "reason": "blank_or_cover"},
        )

        self.assertEqual(response.status_code, 200)
        coverage = response.get_json()["index_coverage"]
        self.assertEqual(coverage["empty_pages"], 0)
        self.assertEqual(coverage["ignored_empty_pages"], 2)
        self.assertEqual(coverage["ignored_empty_page_numbers"], [2, 3])
        self.assertIn("已确认无需检索 2 页", coverage["coverage_statement"])

        with open(pdf_path, "r", encoding="utf-8") as f:
            stored_doc = json.load(f)
        self.assertEqual(stored_doc["ignored_empty_pages"], [2, 3])

        report = self.client.get("/api/index-coverage").get_json()
        docs = {doc["doc_id"]: doc for doc in report["documents"]}
        self.assertEqual(docs["pdf-doc"]["empty_pages"], 0)
        self.assertEqual(docs["pdf-doc"]["ignored_empty_pages"], 2)
        self.assertFalse(docs["pdf-doc"]["warning"])
        self.assertIn("已确认无需检索", docs["pdf-doc"]["risk_statement"])
        self.assertEqual(report["summary"]["empty_pages"], 0)

    def test_ignored_empty_pages_can_be_restored_to_coverage_risk(self):
        pdf_path = os.path.join(self.workspace, "pdf-doc.json")
        with open(pdf_path, "r", encoding="utf-8") as f:
            doc = json.load(f)
        doc["page_count"] = 3
        doc["pages"] = [
            {"page": 1, "content": "第一页有可检索文本"},
            {"page": 2, "content": ""},
        ]
        with open(pdf_path, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)

        self.client.post(
            "/api/documents/pdf-doc/ignored-empty-pages",
            json={"pages": [2, 3], "reason": "blank_or_cover"},
        )

        response = self.client.post(
            "/api/documents/pdf-doc/ignored-empty-pages/remove",
            json={"pages": [3]},
        )

        self.assertEqual(response.status_code, 200)
        coverage = response.get_json()["index_coverage"]
        self.assertEqual(coverage["empty_pages"], 1)
        self.assertEqual(coverage["empty_page_numbers"], [3])
        self.assertEqual(coverage["ignored_empty_pages"], 1)
        self.assertEqual(coverage["ignored_empty_page_numbers"], [2])

        with open(pdf_path, "r", encoding="utf-8") as f:
            stored_doc = json.load(f)
        self.assertEqual(stored_doc["ignored_empty_pages"], [2])

        report = self.client.get("/api/index-coverage").get_json()
        docs = {doc["doc_id"]: doc for doc in report["documents"]}
        self.assertEqual(docs["pdf-doc"]["status"], "partial")
        self.assertEqual(docs["pdf-doc"]["empty_page_numbers"], [3])
        self.assertTrue(docs["pdf-doc"]["warning"])
        self.assertEqual(report["summary"]["empty_pages"], 1)

    def test_ocr_document_requires_sampling_review_until_accepted(self):
        pdf_path = os.path.join(self.workspace, "pdf-doc.json")
        with open(pdf_path, "r", encoding="utf-8") as f:
            doc = json.load(f)
        doc["text_source"] = "ocr"
        doc["page_count"] = 1
        doc["pages"] = [{"page": 1, "content": "OCR 可检索文本", "source": "ocr"}]
        with open(pdf_path, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)

        with open(os.path.join(self.workspace, "_meta.json"), "r", encoding="utf-8") as f:
            meta = json.load(f)
        meta["pdf-doc"]["text_source"] = "ocr"
        with open(os.path.join(self.workspace, "_meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False)

        report = self.client.get("/api/index-coverage").get_json()
        docs = {doc["doc_id"]: doc for doc in report["documents"]}
        self.assertTrue(docs["pdf-doc"]["ocr"])
        self.assertTrue(docs["pdf-doc"]["warning"])
        self.assertEqual(docs["pdf-doc"]["ocr_review_status"], "pending")
        self.assertEqual(report["summary"]["ocr_review_pending_documents"], 1)
        self.assertEqual(report["summary"]["ocr_gap_documents"], 1)
        self.assertEqual(report["summary"]["ocr_gap_rate"], 100)

        response = self.client.post(
            "/api/documents/pdf-doc/ocr-review",
            json={"status": "accepted", "sample_pages": [1], "note": "抽样通过"},
        )

        self.assertEqual(response.status_code, 200)
        coverage = response.get_json()["index_coverage"]
        self.assertEqual(coverage["ocr_review_status"], "accepted")
        self.assertEqual(coverage["ocr_review_sample_pages"], [1])

        reviewed_report = self.client.get("/api/index-coverage").get_json()
        reviewed_docs = {doc["doc_id"]: doc for doc in reviewed_report["documents"]}
        self.assertFalse(reviewed_docs["pdf-doc"]["warning"])
        self.assertEqual(reviewed_docs["pdf-doc"]["ocr_review_status"], "accepted")
        self.assertEqual(reviewed_report["summary"]["ocr_reviewed_documents"], 1)
        self.assertEqual(reviewed_report["summary"]["ocr_gap_documents"], 0)
        self.assertEqual(reviewed_report["summary"]["ocr_gap_rate"], 0)

    def test_ocr_review_rejects_non_ocr_documents(self):
        response = self.client.post(
            "/api/documents/pdf-doc/ocr-review",
            json={"status": "accepted", "sample_pages": [1]},
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("仅 OCR 文献", response.get_json()["error"])

    def test_reindex_document_creates_force_reindex_job(self):
        response = self.client.post("/api/documents/pdf-doc/reindex")

        self.assertEqual(response.status_code, 200)
        job = response.get_json()["job"]
        self.assertEqual(job["status"], "queued")
        self.assertEqual(job["stage"], "queued")
        self.assertEqual(job["message"], "等待重新索引")
        self.assertTrue(job["force_reindex"])
        self.assertEqual(job["source_doc_id"], "pdf-doc")
        self.assertEqual(job["filename"], "paper.pdf")

        jobs = self.client.get("/api/jobs").get_json()["jobs"]
        self.assertEqual(jobs[0]["job_id"], job["job_id"])
        self.assertTrue(jobs[0]["force_reindex"])

    def test_reindex_document_reuses_active_job_for_same_source_document(self):
        first_response = self.client.post("/api/documents/pdf-doc/reindex")
        second_response = self.client.post("/api/documents/pdf-doc/reindex")
        third_response = self.client.post("/api/documents/pdf-doc/reindex")

        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(second_response.status_code, 200)
        self.assertEqual(third_response.status_code, 200)
        first_payload = first_response.get_json()
        second_payload = second_response.get_json()
        third_payload = third_response.get_json()
        self.assertFalse(first_payload.get("reused"))
        self.assertTrue(second_payload.get("reused"))
        self.assertTrue(third_payload.get("reused"))
        self.assertEqual(second_payload["job"]["job_id"], first_payload["job"]["job_id"])
        self.assertEqual(third_payload["job"]["job_id"], first_payload["job"]["job_id"])

        jobs = self.client.get("/api/jobs").get_json()["jobs"]
        reindex_jobs = [
            job for job in jobs
            if job.get("force_reindex") and job.get("source_doc_id") == "pdf-doc"
        ]
        self.assertEqual(len(reindex_jobs), 1)

    def test_jobs_are_persisted_across_app_instances(self):
        with open(self.sample_path, "rb") as f:
            response = self.client.post(
                "/api/batch-upload",
                data={"files": [(f, "sample.md")]},
                content_type="multipart/form-data",
            )

        self.assertEqual(response.status_code, 200)
        job = response.get_json()["jobs"][0]
        self.assertTrue(os.path.exists(os.path.join(self.workspace, "_jobs.json")))

        fresh_app = create_app(workspace=self.workspace, upload_dir=self.uploads, start_worker=False)
        fresh_client = fresh_app.test_client()
        jobs = fresh_client.get("/api/jobs").get_json()["jobs"]

        self.assertEqual(jobs[0]["job_id"], job["job_id"])
        self.assertEqual(jobs[0]["status"], "completed")
        self.assertEqual(jobs[0]["stage"], "duplicate")

    def test_unfinished_persisted_jobs_survive_restart_as_interrupted_without_worker(self):
        response = self.client.post("/api/documents/pdf-doc/reindex")

        self.assertEqual(response.status_code, 200)
        queued_job = response.get_json()["job"]

        fresh_app = create_app(workspace=self.workspace, upload_dir=self.uploads, start_worker=False)
        fresh_client = fresh_app.test_client()
        jobs = fresh_client.get("/api/jobs").get_json()["jobs"]
        restarted_job = next(job for job in jobs if job["job_id"] == queued_job["job_id"])

        self.assertEqual(restarted_job["status"], "failed")
        self.assertEqual(restarted_job["stage"], "failed")
        self.assertIn("服务重启", restarted_job["message"])
        self.assertEqual(restarted_job["source_doc_id"], "pdf-doc")

    def test_failed_job_can_be_retried(self):
        response = self.client.post("/api/documents/pdf-doc/reindex")
        queued_job = response.get_json()["job"]

        fresh_app = create_app(workspace=self.workspace, upload_dir=self.uploads, start_worker=False)
        fresh_client = fresh_app.test_client()
        retry_response = fresh_client.post(f"/api/jobs/{queued_job['job_id']}/retry")

        self.assertEqual(retry_response.status_code, 200)
        retried_job = retry_response.get_json()["job"]
        self.assertEqual(retried_job["status"], "queued")
        self.assertEqual(retried_job["stage"], "queued")
        self.assertIn("重试", retried_job["message"])
        self.assertEqual(retried_job["manual_retry_count"], 1)
        self.assertGreaterEqual(retried_job["max_attempts"], retried_job["attempt"] + 1)

    def test_retry_rejects_non_failed_job(self):
        response = self.client.post("/api/documents/pdf-doc/reindex")
        queued_job = response.get_json()["job"]

        retry_response = self.client.post(f"/api/jobs/{queued_job['job_id']}/retry")

        self.assertEqual(retry_response.status_code, 400)
        self.assertIn("不是失败状态", retry_response.get_json()["error"])

    def test_document_versions_returns_reindex_lineage(self):
        with open(os.path.join(self.workspace, "pdf-doc.json"), "r", encoding="utf-8") as f:
            original_doc = json.load(f)

        version_doc = dict(original_doc)
        version_doc.update(
            {
                "id": "pdf-doc-v2",
                "doc_name": "paper v2.pdf",
                "index_version": 2,
                "lineage_root_doc_id": "pdf-doc",
                "previous_doc_id": "pdf-doc",
                "supersedes_doc_id": "pdf-doc",
                "reindex_job_id": "job-v2",
            }
        )
        with open(os.path.join(self.workspace, "pdf-doc-v2.json"), "w", encoding="utf-8") as f:
            json.dump(version_doc, f, ensure_ascii=False)

        with open(os.path.join(self.workspace, "_meta.json"), "r", encoding="utf-8") as f:
            meta = json.load(f)
        meta["pdf-doc"].update(
            {
                "index_version": 1,
                "lineage_root_doc_id": "pdf-doc",
                "superseded_by_doc_id": "pdf-doc-v2",
            }
        )
        meta["pdf-doc-v2"] = {
            "type": "pdf",
            "doc_name": "paper v2.pdf",
            "doc_description": "Reindexed PDF",
            "path": original_doc["path"],
            "page_count": 1,
            "index_version": 2,
            "lineage_root_doc_id": "pdf-doc",
            "previous_doc_id": "pdf-doc",
            "supersedes_doc_id": "pdf-doc",
            "reindex_job_id": "job-v2",
        }
        with open(os.path.join(self.workspace, "_meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False)

        response = self.client.get("/api/documents/pdf-doc-v2/versions")

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["lineage_root_doc_id"], "pdf-doc")
        self.assertEqual([item["doc_id"] for item in payload["versions"]], ["pdf-doc-v2", "pdf-doc"])
        self.assertEqual(payload["versions"][0]["index_version"], 2)
        self.assertEqual(payload["versions"][0]["previous_doc_id"], "pdf-doc")
        self.assertEqual(payload["versions"][1]["superseded_by_doc_id"], "pdf-doc-v2")

    def test_research_all_mode_groups_matches_by_document_with_framework(self):
        response = self.client.post(
            "/api/research",
            json={"mode": "all", "query": "人才", "per_doc_limit": 1},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        docs = {doc["doc_id"]: doc for doc in payload["documents"]}
        self.assertEqual(payload["total_documents"], 2)
        self.assertEqual(payload["searched_documents"], 2)
        self.assertEqual(payload["skipped_documents"], 1)
        self.assertIn(self.doc_id, docs)
        self.assertIn("pdf-doc", docs)
        self.assertEqual(docs[self.doc_id]["matches"][0]["location_label"], "行 4")
        self.assertEqual(docs[self.doc_id]["matches"][0]["framework"], ["Root", "Child"])
        self.assertIn("人才", docs[self.doc_id]["matches"][0]["snippet"])
        self.assertEqual(docs["pdf-doc"]["match_count"], 2)

    def test_research_all_mode_dedupes_active_duplicate_indexes(self):
        self._add_available_duplicate_pdf_doc()

        response = self.client.post(
            "/api/research",
            json={"mode": "all", "query": "人才"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["candidate_documents"], 3)
        self.assertEqual(payload["searched_documents"], 2)
        self.assertEqual(payload["skipped_documents"], 1)
        self.assertEqual(payload["total_matches"], 3)
        doc_ids = {doc["doc_id"] for doc in payload["documents"]}
        self.assertIn("pdf-doc", doc_ids)
        self.assertNotIn("pdf-doc-duplicate", doc_ids)
        audit_doc_ids = {doc["doc_id"] for doc in payload["evidence"]["audit"]["documents"]}
        self.assertIn("pdf-doc", audit_doc_ids)
        self.assertNotIn("pdf-doc-duplicate", audit_doc_ids)

    def test_research_returns_credibility_evidence(self):
        response = self.client.post(
            "/api/research",
            json={"mode": "all", "query": "人才"},
        )

        self.assertEqual(response.status_code, 200)
        evidence = response.get_json()["evidence"]
        self.assertEqual(evidence["scope"]["mode"], "all")
        self.assertEqual(evidence["scope"]["candidate_documents"], 3)
        self.assertEqual(evidence["scope"]["searched_documents"], 2)
        self.assertEqual(evidence["scope"]["matched_documents"], 2)
        self.assertEqual(evidence["scope"]["searched_pages"], 1)
        self.assertEqual(evidence["scope"]["searched_lines"], 10)
        self.assertEqual(evidence["matches"]["total"], 3)
        self.assertEqual(evidence["matches"]["source_counts"]["page"], 2)
        self.assertEqual(evidence["matches"]["source_counts"]["structure"], 1)
        self.assertIn("结构摘要线索", evidence["source_labels"]["structure"])

    def test_research_returns_user_facing_assurance_summary(self):
        response = self.client.post(
            "/api/research",
            json={"mode": "all", "query": "人才", "per_doc_limit": 1},
        )

        self.assertEqual(response.status_code, 200)
        assurance = response.get_json()["search_assurance"]
        self.assertEqual(assurance["title"], "本次检索可信度")
        self.assertEqual(assurance["risk_level"], "warning")
        self.assertIn("已检索 2/3 篇候选文献", assurance["scope_statement"])
        self.assertIn("原文命中", assurance["verification_statement"])
        self.assertTrue(any(action["key"] == "review_sources" for action in assurance["repair_actions"]))
        self.assertTrue(any(action["key"] == "refine_results" for action in assurance["repair_actions"]))
        self.assertFalse(any(action["key"] == "show_all_matches" for action in assurance["repair_actions"]))

    def test_research_message_explains_related_content_source_breakdown(self):
        response = self.client.post(
            "/api/research",
            json={"mode": "all", "query": "人才"},
        )

        self.assertEqual(response.status_code, 200)
        message = response.get_json()["message"]
        self.assertIn("相关文献", message)
        self.assertIn("原文可复核命中 2 处", message)
        self.assertIn("结构摘要线索 1 处", message)

    def test_research_evidence_includes_audit_report(self):
        response = self.client.post(
            "/api/research",
            json={"mode": "all", "query": "人才"},
        )

        self.assertEqual(response.status_code, 200)
        audit = response.get_json()["evidence"]["audit"]
        self.assertEqual(audit["query"], "人才")
        self.assertEqual(audit["search_type"], "research")
        self.assertEqual(audit["verifiable_matches"], 2)
        self.assertEqual(audit["structure_clues"], 1)
        self.assertFalse(audit["document_coverage_complete"])
        audit_docs = {doc["doc_id"]: doc for doc in audit["documents"]}
        self.assertEqual(set(audit_docs), {self.doc_id, "pdf-doc", "dup-doc"})
        self.assertEqual(audit_docs[self.doc_id]["structure_clues"], 1)
        self.assertEqual(audit_docs["pdf-doc"]["verifiable_matches"], 2)
        self.assertTrue(audit_docs["dup-doc"]["skipped"])

    def test_research_all_mode_searches_document_names_first(self):
        response = self.client.post(
            "/api/research",
            json={"mode": "all", "query": "paper.pdf"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["search_strategy"], "document_first")
        self.assertEqual(payload["candidate_documents"], 1)
        self.assertEqual(payload["total_documents"], 1)
        document = payload["documents"][0]
        self.assertEqual(document["doc_id"], "pdf-doc")
        self.assertEqual(document["ranking_tier"], "document_name")
        self.assertIn("文献名称", document["ranking_tier_label"])
        self.assertIn("查询直接指向文献名称", document["ranking_explanation"])
        self.assertEqual(document["matches"][0]["location_label"], "文献信息")
        self.assertEqual(document["matches"][0]["title"], "文献名称")
        self.assertIn("paper.pdf", document["matches"][0]["snippet"])

    def test_research_prioritizes_pdf_source_lines_over_metadata_and_summaries(self):
        pdf_path = os.path.join(self.workspace, "pdf-doc.json")
        with open(pdf_path, "r", encoding="utf-8") as f:
            doc = json.load(f)
        doc["doc_name"] = "大数据白皮书2020.pdf"
        doc["doc_description"] = "关于数据战略的白皮书"
        doc["structure"] = [
            {
                "title": "Preface",
                "start_index": 1,
                "end_index": 7,
                "summary": "Preface 该部分文档是前言、目录及第一章开头内容，涵盖大数据技术、产业和应用。",
            }
        ]
        doc["pages"] = [
            {"page": 1, "content": "大数据白皮书（2020 年）"},
            {
                "page": 7,
                "content": (
                    "当前，全球数据量仍在飞速增长的阶段。根据国际权威机构\n"
                    "Statista的统计和预测，2020 年全球数据产生量预计达到 47ZB。"
                ),
            },
        ]
        with open(pdf_path, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)

        response = self.client.post(
            "/api/research",
            json={"mode": "single", "doc_id": "pdf-doc", "query": "数据", "per_doc_limit": 5},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        first_match = payload["documents"][0]["matches"][0]
        self.assertEqual(first_match["location_label"], "第 7 页 · 第 1 行")
        self.assertIn("当前，全球数据量", first_match["snippet"])
        self.assertEqual(first_match.get("source"), "page")

    def test_research_spreads_pdf_source_matches_across_pages_before_repeating_page(self):
        pdf_path = os.path.join(self.workspace, "pdf-doc.json")
        with open(pdf_path, "r", encoding="utf-8") as f:
            doc = json.load(f)
        doc["doc_name"] = "大数据白皮书2020.pdf"
        doc["doc_description"] = "关于数据战略的白皮书"
        doc["pages"] = [
            {
                "page": 3,
                "content": "\n".join(
                    [
                        "数据产业发展迅速。",
                        "数据要素价值提升。",
                        "数据治理持续推进。",
                        "数据应用不断深化。",
                    ]
                ),
            },
            {"page": 7, "content": "当前，全球数据量仍在飞速增长的阶段。"},
        ]
        with open(pdf_path, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)

        response = self.client.post(
            "/api/research",
            json={"mode": "single", "doc_id": "pdf-doc", "query": "数据", "per_doc_limit": 4},
        )

        self.assertEqual(response.status_code, 200)
        matches = response.get_json()["documents"][0]["matches"]
        self.assertIn("第 7 页 · 第 1 行", [match["location_label"] for match in matches])
        self.assertEqual(matches[0]["location_label"], "第 3 页 · 第 1 行")
        self.assertEqual(matches[1]["location_label"], "第 7 页 · 第 1 行")

    def test_research_ranks_body_sentences_before_catalog_lines(self):
        pdf_path = os.path.join(self.workspace, "pdf-doc.json")
        with open(pdf_path, "r", encoding="utf-8") as f:
            doc = json.load(f)
        doc["pages"] = [
            {"page": 4, "content": "一、各国的数据战略................................................................................ 1"},
            {"page": 5, "content": "图1 全球每年产生数据量估算图........................................................... 1"},
            {"page": 7, "content": "当前，全球数据量仍在飞速增长的阶段。根据国际权威机构预测。"},
        ]
        with open(pdf_path, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)

        response = self.client.post(
            "/api/research",
            json={"mode": "single", "doc_id": "pdf-doc", "query": "数据", "per_doc_limit": 3},
        )

        self.assertEqual(response.status_code, 200)
        matches = response.get_json()["documents"][0]["matches"]
        self.assertEqual(matches[0]["location_label"], "第 7 页 · 第 1 行")
        self.assertIn("当前，全球数据量", matches[0]["snippet"])

    def test_research_reranks_more_relevant_source_lines_before_earlier_generic_hits(self):
        pdf_path = os.path.join(self.workspace, "pdf-doc.json")
        with open(pdf_path, "r", encoding="utf-8") as f:
            doc = json.load(f)
        doc["pages"] = [
            {"page": 2, "content": "人工智能应用正在普及。"},
            {"page": 7, "content": "人工智能正在改变数据处理方式。"},
        ]
        with open(pdf_path, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)

        response = self.client.post(
            "/api/research",
            json={"mode": "single", "doc_id": "pdf-doc", "query": "人工智能 数据处理", "per_doc_limit": 2},
        )

        self.assertEqual(response.status_code, 200)
        document = response.get_json()["documents"][0]
        matches = document["matches"]
        self.assertEqual(matches[0]["location_label"], "第 7 页 · 第 1 行")
        self.assertGreater(matches[0]["relevance_score"], matches[1]["relevance_score"])
        self.assertIn(matches[0]["relevance_level"], {"medium", "high"})
        self.assertIn("命中", matches[0]["relevance_explanation"])
        self.assertIn("可复核原文", matches[0]["relevance_explanation"])
        self.assertGreater(document["relevance_score"], document["score"])

    def test_research_document_name_hit_limits_content_search_to_that_document(self):
        response = self.client.post(
            "/api/research",
            json={"mode": "all", "query": "sample 人才"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["search_strategy"], "document_first")
        self.assertEqual(payload["candidate_documents"], 1)
        self.assertEqual(payload["documents"][0]["doc_id"], self.doc_id)
        self.assertNotIn("pdf-doc", {doc["doc_id"] for doc in payload["documents"]})

    def test_research_all_mode_searches_content_outside_metadata_hits(self):
        metadata_doc_path = os.path.join(self.workspace, "metadata-doc.json")
        with open(metadata_doc_path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "id": "metadata-doc",
                    "type": "pdf",
                    "path": os.path.join(self.tmpdir, "metadata.pdf"),
                    "doc_name": "metadata.pdf",
                    "doc_description": "人工智能相关文献",
                    "page_count": 1,
                    "structure": [],
                    "pages": [{"page": 1, "content": "这里没有目标词"}],
                },
                f,
                ensure_ascii=False,
            )
        content_doc_path = os.path.join(self.workspace, "content-doc.json")
        with open(content_doc_path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "id": "content-doc",
                    "type": "pdf",
                    "path": os.path.join(self.tmpdir, "content.pdf"),
                    "doc_name": "content.pdf",
                    "doc_description": "普通文献",
                    "page_count": 1,
                    "structure": [],
                    "pages": [{"page": 2, "content": "人工智能正在改变数据处理方式。"}],
                },
                f,
                ensure_ascii=False,
            )
        meta_path = os.path.join(self.workspace, "_meta.json")
        with open(meta_path, "r", encoding="utf-8") as f:
            meta = json.load(f)
        meta["metadata-doc"] = {
            "type": "pdf",
            "doc_name": "metadata.pdf",
            "doc_description": "人工智能相关文献",
            "path": os.path.join(self.tmpdir, "metadata.pdf"),
            "page_count": 1,
        }
        meta["content-doc"] = {
            "type": "pdf",
            "doc_name": "content.pdf",
            "doc_description": "普通文献",
            "path": os.path.join(self.tmpdir, "content.pdf"),
            "page_count": 1,
        }
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False)

        response = self.client.post(
            "/api/research",
            json={"mode": "all", "query": "人工智能", "doc_limit": 10},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        doc_ids = {doc["doc_id"] for doc in payload["documents"]}
        self.assertIn("metadata-doc", doc_ids)
        self.assertIn("content-doc", doc_ids)
        self.assertEqual(payload["candidate_documents"], 5)
        self.assertEqual(payload["searched_documents"], 4)
        self.assertEqual(payload["skipped_documents"], 1)

    def test_research_document_ranking_prioritizes_evidence_sources_across_documents(self):
        ranking_docs = {
            "ranking-page-doc": {
                "id": "ranking-page-doc",
                "type": "pdf",
                "path": os.path.join(self.tmpdir, "ranking-page.pdf"),
                "doc_name": "ranking-page.pdf",
                "doc_description": "普通文献",
                "page_count": 1,
                "structure": [],
                "pages": [{"page": 1, "content": "量子合规落地需要原文证据。"}],
            },
            "ranking-structure-doc": {
                "id": "ranking-structure-doc",
                "type": "pdf",
                "path": os.path.join(self.tmpdir, "ranking-structure.pdf"),
                "doc_name": "ranking-structure.pdf",
                "doc_description": "普通文献",
                "page_count": 1,
                "structure": [
                    {
                        "title": "结构章节",
                        "start_index": 1,
                        "end_index": 1,
                        "summary": "量子合规只出现在结构摘要中。",
                    }
                ],
                "pages": [{"page": 1, "content": "这里没有目标词"}],
            },
            "ranking-metadata-doc": {
                "id": "ranking-metadata-doc",
                "type": "pdf",
                "path": os.path.join(self.tmpdir, "ranking-metadata.pdf"),
                "doc_name": "量子合规白皮书.pdf",
                "doc_description": "普通文献",
                "page_count": 1,
                "structure": [],
                "pages": [{"page": 1, "content": "这里没有目标词"}],
            },
        }
        for doc_id, doc in ranking_docs.items():
            with open(os.path.join(self.workspace, f"{doc_id}.json"), "w", encoding="utf-8") as f:
                json.dump(doc, f, ensure_ascii=False)

        meta_path = os.path.join(self.workspace, "_meta.json")
        with open(meta_path, "r", encoding="utf-8") as f:
            meta = json.load(f)
        for doc_id, doc in ranking_docs.items():
            meta[doc_id] = {
                "type": doc["type"],
                "doc_name": doc["doc_name"],
                "doc_description": doc["doc_description"],
                "path": doc["path"],
                "page_count": doc["page_count"],
            }
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False)

        response = self.client.post(
            "/api/research",
            json={"mode": "all", "query": "量子合规", "doc_limit": 10},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        ranked_ids = [
            doc["doc_id"]
            for doc in payload["documents"]
            if doc["doc_id"] in ranking_docs
        ]
        self.assertEqual(
            ranked_ids,
            ["ranking-page-doc", "ranking-structure-doc", "ranking-metadata-doc"],
        )
        docs = {doc["doc_id"]: doc for doc in payload["documents"]}
        self.assertEqual(docs["ranking-page-doc"]["ranking_tier"], "page")
        self.assertEqual(docs["ranking-structure-doc"]["ranking_tier"], "structure")
        self.assertEqual(docs["ranking-metadata-doc"]["ranking_tier"], "metadata_name")
        self.assertGreater(
            docs["ranking-page-doc"]["ranking_priority"],
            docs["ranking-structure-doc"]["ranking_priority"],
        )
        self.assertGreater(
            docs["ranking-structure-doc"]["ranking_priority"],
            docs["ranking-metadata-doc"]["ranking_priority"],
        )
        self.assertIn("原文可复核命中", docs["ranking-page-doc"]["ranking_explanation"])
        self.assertIn("结构摘要线索", docs["ranking-structure-doc"]["ranking_explanation"])
        self.assertIn("文献信息线索", docs["ranking-metadata-doc"]["ranking_explanation"])

    def test_research_document_ranking_uses_core_query_term_coverage_before_hit_volume(self):
        focused_doc = {
            "id": "coverage-focused-doc",
            "type": "pdf",
            "path": os.path.join(self.tmpdir, "coverage-focused.pdf"),
            "doc_name": "coverage-focused.pdf",
            "doc_description": "普通文献",
            "page_count": 1,
            "structure": [],
            "pages": [{"page": 1, "content": "量子合规和风险治理需要联合落地。"}],
        }
        broad_doc = {
            "id": "coverage-broad-doc",
            "type": "pdf",
            "path": os.path.join(self.tmpdir, "coverage-broad.pdf"),
            "doc_name": "coverage-broad.pdf",
            "doc_description": "普通文献",
            "page_count": 1,
            "structure": [],
            "pages": [
                {
                    "page": 1,
                    "content": "\n".join(f"量子合规泛化材料 {index}" for index in range(20)),
                }
            ],
        }
        for doc_id, doc in {"coverage-focused-doc": focused_doc, "coverage-broad-doc": broad_doc}.items():
            with open(os.path.join(self.workspace, f"{doc_id}.json"), "w", encoding="utf-8") as f:
                json.dump(doc, f, ensure_ascii=False)

        meta_path = os.path.join(self.workspace, "_meta.json")
        with open(meta_path, "r", encoding="utf-8") as f:
            meta = json.load(f)
        for doc_id, doc in {"coverage-focused-doc": focused_doc, "coverage-broad-doc": broad_doc}.items():
            meta[doc_id] = {
                "type": doc["type"],
                "doc_name": doc["doc_name"],
                "doc_description": doc["doc_description"],
                "path": doc["path"],
                "page_count": doc["page_count"],
            }
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False)

        response = self.client.post(
            "/api/research",
            json={"mode": "all", "query": "量子合规 风险治理", "doc_limit": 10},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        ranked_ids = [doc["doc_id"] for doc in payload["documents"] if doc["doc_id"].startswith("coverage-")]
        self.assertEqual(ranked_ids[:2], ["coverage-focused-doc", "coverage-broad-doc"])
        docs = {doc["doc_id"]: doc for doc in payload["documents"]}
        self.assertEqual(docs["coverage-focused-doc"]["query_term_coverage_count"], 2)
        self.assertEqual(docs["coverage-focused-doc"]["query_term_coverage_total"], 2)
        self.assertLess(docs["coverage-broad-doc"]["query_term_coverage_count"], 2)
        self.assertIn("核心查询词覆盖 2/2", docs["coverage-focused-doc"]["ranking_explanation"])

    def test_research_expands_common_domain_terms(self):
        content_doc_path = os.path.join(self.workspace, "ai-content-doc.json")
        with open(content_doc_path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "id": "ai-content-doc",
                    "type": "pdf",
                    "path": os.path.join(self.tmpdir, "ai-content.pdf"),
                    "doc_name": "ai-content.pdf",
                    "doc_description": "普通文献",
                    "page_count": 1,
                    "structure": [],
                    "pages": [{"page": 2, "content": "人工智能正在改变数据处理方式。"}],
                },
                f,
                ensure_ascii=False,
            )
        meta_path = os.path.join(self.workspace, "_meta.json")
        with open(meta_path, "r", encoding="utf-8") as f:
            meta = json.load(f)
        meta["ai-content-doc"] = {
            "type": "pdf",
            "doc_name": "ai-content.pdf",
            "doc_description": "普通文献",
            "path": os.path.join(self.tmpdir, "ai-content.pdf"),
            "page_count": 1,
        }
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False)

        response = self.client.post(
            "/api/research",
            json={"mode": "all", "query": "AI", "doc_limit": 10},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        docs = {doc["doc_id"]: doc for doc in payload["documents"]}
        self.assertIn("ai-content-doc", docs)
        match = docs["ai-content-doc"]["matches"][0]
        self.assertEqual(match["location_label"], "第 2 页 · 第 1 行")
        self.assertIn("人工智能", match["snippet"])
        self.assertIn("人工智能", match["matched_terms"])

    def test_research_single_mode_only_searches_selected_document(self):
        response = self.client.post(
            "/api/research",
            json={"mode": "single", "doc_id": self.doc_id, "query": "人才"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["total_documents"], 1)
        self.assertEqual(payload["documents"][0]["doc_id"], self.doc_id)

    def test_research_limits_returned_matches_per_document_but_keeps_total_count(self):
        response = self.client.post(
            "/api/research",
            json={"mode": "single", "doc_id": "pdf-doc", "query": "人才", "per_doc_limit": 1},
        )

        self.assertEqual(response.status_code, 200)
        document = response.get_json()["documents"][0]
        self.assertEqual(document["match_count"], 2)
        self.assertEqual(document["shown_match_count"], 1)
        self.assertEqual(len(document["matches"]), 1)

    def test_research_single_mode_requires_document_id(self):
        response = self.client.post(
            "/api/research",
            json={"mode": "single", "query": "人才"},
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("请选择一篇文献", response.get_json()["error"])

    def test_research_returns_empty_message_when_nothing_matches(self):
        response = self.client.post(
            "/api/research",
            json={"mode": "all", "query": "不存在的研究问题"},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["total_matches"], 0)
        self.assertEqual(payload["documents"], [])
        self.assertIn("没有找到", payload["message"])

    def test_batch_upload_marks_duplicate_without_reindexing(self):
        with open(self.sample_path, "rb") as f:
            response = self.client.post(
                "/api/batch-upload",
                data={"files": [(f, "sample.md")]},
                content_type="multipart/form-data",
            )

        self.assertEqual(response.status_code, 200)
        job = response.get_json()["jobs"][0]
        self.assertEqual(job["status"], "completed")
        self.assertEqual(job["stage"], "duplicate")
        self.assertIn(job["doc_id"], {self.doc_id, "dup-doc"})

        jobs = self.client.get("/api/jobs").get_json()["jobs"]
        self.assertEqual(jobs[0]["status"], "completed")

    def test_batch_upload_rejects_invalid_pdf_and_records_audit_log(self):
        response = self.client.post(
            "/api/batch-upload",
            data={"files": [(BytesIO(b"not a pdf"), "bad.pdf")]},
            content_type="multipart/form-data",
        )

        self.assertEqual(response.status_code, 200)
        job = response.get_json()["jobs"][0]
        self.assertEqual(job["status"], "failed")
        self.assertIn("PDF 文件头无效", job["message"])

        audit = self.client.get("/api/audit-log?limit=5").get_json()["events"]
        self.assertTrue(any(event["action"] == "batch_upload_rejected" for event in audit))
        self.assertTrue(os.path.exists(os.path.join(self.workspace, "_audit_log.jsonl")))

    def test_batch_upload_detects_legacy_duplicate_without_stored_hash(self):
        legacy_path = os.path.join(self.tmpdir, "legacy.md")
        with open(legacy_path, "w", encoding="utf-8") as f:
            f.write("# Legacy\n\n已有历史文献\n")

        legacy_doc = {
            "id": "legacy-doc",
            "type": "md",
            "path": legacy_path,
            "doc_name": "legacy.md",
            "doc_description": "Legacy document without hash metadata",
            "line_count": 3,
            "structure": [],
        }
        with open(os.path.join(self.workspace, "legacy-doc.json"), "w", encoding="utf-8") as f:
            json.dump(legacy_doc, f, ensure_ascii=False)
        with open(os.path.join(self.workspace, "_meta.json"), "r", encoding="utf-8") as f:
            meta = json.load(f)
        meta["legacy-doc"] = {
            "type": "md",
            "doc_name": "legacy.md",
            "doc_description": "Legacy document without hash metadata",
            "path": legacy_path,
            "line_count": 3,
        }
        with open(os.path.join(self.workspace, "_meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False)

        with open(legacy_path, "rb") as f:
            response = self.client.post(
                "/api/batch-upload",
                data={"files": [(f, "legacy.md")]},
                content_type="multipart/form-data",
            )

        self.assertEqual(response.status_code, 200)
        job = response.get_json()["jobs"][0]
        self.assertEqual(job["status"], "completed")
        self.assertEqual(job["stage"], "duplicate")
        self.assertEqual(job["doc_id"], "legacy-doc")

    def test_batch_upload_does_not_overwrite_existing_upload_before_duplicate_check(self):
        existing_upload_path = os.path.join(self.uploads, "same-name.md")
        with open(existing_upload_path, "w", encoding="utf-8") as f:
            f.write("# Original\n\n历史文献\n")

        existing_doc = {
            "id": "same-name-doc",
            "type": "md",
            "path": existing_upload_path,
            "doc_name": "same-name.md",
            "doc_description": "Existing upload without hash metadata",
            "line_count": 3,
            "structure": [],
        }
        with open(os.path.join(self.workspace, "same-name-doc.json"), "w", encoding="utf-8") as f:
            json.dump(existing_doc, f, ensure_ascii=False)
        with open(os.path.join(self.workspace, "_meta.json"), "r", encoding="utf-8") as f:
            meta = json.load(f)
        meta["same-name-doc"] = {
            "type": "md",
            "doc_name": "same-name.md",
            "doc_description": "Existing upload without hash metadata",
            "path": existing_upload_path,
            "line_count": 3,
        }
        with open(os.path.join(self.workspace, "_meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False)

        incoming_path = os.path.join(self.tmpdir, "incoming-same-name.md")
        with open(incoming_path, "w", encoding="utf-8") as f:
            f.write("# Different\n\n新文献\n")

        with open(incoming_path, "rb") as f:
            response = self.client.post(
                "/api/batch-upload",
                data={"files": [(f, "same-name.md")]},
                content_type="multipart/form-data",
            )

        self.assertEqual(response.status_code, 200)
        job = response.get_json()["jobs"][0]
        self.assertNotEqual(job["stage"], "duplicate")
        with open(existing_upload_path, "r", encoding="utf-8") as f:
            self.assertIn("# Original", f.read())

    def test_hide_document_removes_it_from_default_list_without_deleting_file(self):
        response = self.client.post(f"/api/documents/{self.doc_id}/hide")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(os.path.exists(os.path.join(self.workspace, f"{self.doc_id}.json")))

        listed = self.client.get("/api/documents").get_json()["documents"]
        self.assertNotIn(self.doc_id, {doc["doc_id"] for doc in listed})

        hidden = self.client.get("/api/documents?include_hidden=1").get_json()["documents"]
        hidden_by_id = {doc["doc_id"]: doc for doc in hidden}
        self.assertTrue(hidden_by_id[self.doc_id]["hidden"])


if __name__ == "__main__":
    unittest.main()
