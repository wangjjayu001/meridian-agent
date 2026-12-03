# 部署与维护

## 环境

推荐使用 Linux AMD64 或支持 Linux 容器的 Docker Desktop，安装 Docker Compose v2 与 Node.js 18+。整套服务包含前端、Java 后端、Python 执行器、MySQL、Milvus、etcd 和 MinIO；建议开发机为容器分配 8 GB 以上内存并预留模型和数据空间，实际占用取决于任务与文档量。

## 首次启动

```bash
git clone https://github.com/wangjjayu001/meridian-agent.git
cd meridian-agent
node scripts/init-env.mjs
docker compose --env-file deploy/.env -f deploy/compose.yml up -d --build --wait --wait-timeout 300
```

打开 http://127.0.0.1:5573 ，注册首个管理员账号，然后按 [使用指南](USER_GUIDE.md) 配置模型。没有预置账号、模型密钥或业务数据。初始化脚本生成随机数据库密码、加密密钥和内部令牌；已有 `.env` 不会被覆盖。

首次构建需要下载镜像、Java/Python/Node 依赖和 CPU PyTorch。首次使用检索时需要下载 embedding 模型。遇到镜像源网络问题，可设置 Dockerfile 支持的 `BACKEND_BUILD_IMAGE`、`BACKEND_RUNTIME_IMAGE`、`FRONTEND_BUILD_IMAGE`、`FRONTEND_RUNTIME_IMAGE` 构建参数；不要关闭证书校验。

## 日常操作

```bash
docker compose --env-file deploy/.env -f deploy/compose.yml ps
docker compose --env-file deploy/.env -f deploy/compose.yml logs --tail 80 backend executor
docker compose --env-file deploy/.env -f deploy/compose.yml stop
docker compose --env-file deploy/.env -f deploy/compose.yml up -d --wait --wait-timeout 300
```

更新源码后执行 `up -d --build`。更新前备份 `deploy/.env`、`data/` 与 `deploy/volumes/`，保留原加密密钥，否则已保存凭据可能无法解密。数据库与文件应作为同一备份批次，不能只备份向量索引。

## 公网与 HTTPS

默认只监听本机 5573。要向外提供服务，在前端之前部署 HTTPS 反向代理或已授权的隧道，设置 `CLOUDAI_PUBLIC_URL` 为实际域名，并保留 SSE 流式转发和较长读取超时。数据库、执行器和存储继续在内网运行。

公网入口应限制注册和登录尝试，按需要关闭无需公开的 `/api/internal/`、`/api/public/` 和 `/api/webhooks/` 路径。私有回调走内网。临时隧道的期限、访问提示与速度由服务商决定，不属于平台提供的稳定域名服务。

## 配置与兼容

内部 Java 包名、数据库名和 `CLOUDAI_*` 环境变量是保留的兼容标识，修改产品名无需重命名已有存储或配置。前端产品名称在 `frontend/src/config/brand.ts`，通用起步模板在 `frontend/src/config/project.ts`。

外部评测集成接口默认没有有效令牌，处于关闭状态。如需启用，应配置独立服务凭据、指定评测模型空间并使用内网，不能把内部 API 作为匿名公网入口。

## 本地开发

```bash
cd frontend
npm ci
npm run dev
```

前端默认通过 Vite 配置访问本地 8580 后端。后端需要 Java 17、Maven 和 MySQL；执行器需要 Python 3.12、requirements 中依赖与 Milvus。数据目录、模型 API 和内部回调地址通过环境变量配置；优先使用 Compose 完成首次完整部署。
