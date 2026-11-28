# PageIndex Demo 部署说明

本 demo 仍保留 `backend/run_backend.sh` 和 `frontend/run_frontend.sh` 作为本地开发启动方式。生产化部署建议使用 WSGI 后端、静态前端服务、进程托管和健康检查。

## WSGI 后端

```bash
cd /home/pyt/demo-cqh
source /home/pyt/venv/bin/activate
pip install -r requirements.txt
gunicorn -c deploy/gunicorn.conf.py backend.wsgi:application
```

后端默认监听 `0.0.0.0:3201`。可用环境变量调整：`PAGEINDEX_BIND`、`PAGEINDEX_WORKERS`、`PAGEINDEX_THREADS`、`PAGEINDEX_TIMEOUT`、`PAGEINDEX_LOG_LEVEL`。

## 静态前端

可用 Nginx 直接托管 `frontend/index.html`，示例配置在 `deploy/nginx/pageindex.conf`。该配置监听 `3200` 并把 `/api/` 反向代理到 `127.0.0.1:3201`。

## systemd 与日志

后端 systemd 示例在 `deploy/systemd/pageindex-backend.service`。日志轮转示例在 `deploy/logrotate/pageindex`。部署前先创建日志目录：

```bash
mkdir -p /home/pyt/demo-cqh/logs
```

## 容器部署

```bash
cd /home/pyt/demo-cqh
docker compose up --build
```

Compose 会启动后端容器和 Nginx 前端容器，并挂载 `workspace`、`uploads` 以保留索引和上传文件。

## 健康检查

```bash
cd /home/pyt/demo-cqh
bash deploy/healthcheck.sh
```

检查项包括后端 `/api/health`、后端 `/api/me` 和前端首页。

## 安全配置

公网或多人环境至少配置：

```env
PAGEINDEX_API_TOKEN=change-me
PAGEINDEX_ALLOWED_ORIGINS=https://your-domain.example
PAGEINDEX_LOGIN_ENABLED=1
PAGEINDEX_ADMIN_USER=admin
PAGEINDEX_ADMIN_PASSWORD=change-me
PAGEINDEX_ADMIN_PROJECTS=default
```

默认管理员密码只适合本地 demo，部署前必须修改。
