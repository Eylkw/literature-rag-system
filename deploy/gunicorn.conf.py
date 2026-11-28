import multiprocessing
import os

bind = os.getenv("PAGEINDEX_BIND", "0.0.0.0:3201")
workers = int(os.getenv("PAGEINDEX_WORKERS", max(2, multiprocessing.cpu_count() // 2)))
threads = int(os.getenv("PAGEINDEX_THREADS", "4"))
timeout = int(os.getenv("PAGEINDEX_TIMEOUT", "180"))
accesslog = os.getenv("PAGEINDEX_ACCESS_LOG", "-")
errorlog = os.getenv("PAGEINDEX_ERROR_LOG", "-")
loglevel = os.getenv("PAGEINDEX_LOG_LEVEL", "info")
worker_tmp_dir = os.getenv("PAGEINDEX_WORKER_TMP_DIR", "/tmp")
