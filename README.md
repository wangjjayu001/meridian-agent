# Meridian · 经纬 Agent 平台

**连接模型与工具，构建、运行并持续改进 Agent。**

Meridian 是一个可自部署的 AI 工作流与智能体平台，将模型、提示词、工具、Skills、文档、会话和质量反馈放在同一个工作空间中。适用于知识问答、数据分析、文档报告和周期任务等通用场景。

[使用指南](docs/USER_GUIDE.md) · [记忆回放与电商治理](docs/MEMORY_GOVERNANCE.md) · [部署文档](docs/DEPLOYMENT.md) · [Skills 指南](docs/SKILLS.md) · [问题反馈](https://github.com/wangjjayu001/meridian-agent/issues)

## 平台如何使用

```mermaid
flowchart LR
    A[连接模型与工具] --> B[创建 Agent]
    B --> C[调试与保存版本]
    C --> D[会话 / 定时任务 / 消息触发]
    D --> E[对话 / 产物 / 轨迹]
    E --> F[自动评测与人工复核]
    F --> B
```

1. **准备能力**：在空间中配置模型 Provider、工具、MCP 服务、凭据、Skills 和记忆库。
2. **构建 Agent**：从通用任务、知识问答、数据分析或文档报告模板开始，定义目标、输入输出与执行边界。
3. **调试和版本管理**：输入测试任务，核对回复与工具调用，再保存配置版本。
4. **触发执行**：通过会话、定时任务、消息通道或 Agent 小队调用同一套执行链路。
5. **检查交付**：查看对话、文件产物、执行轨迹和用量。
6. **持续改进**：选择执行记录进行评测和人工打标，依据反馈调整 Agent、Skill 或工具。

## 功能模块

| 模块 | 能力 |
|---|---|
| 智能体 | 提示词、模型、工具、Skills、记忆与子 Agent 配置，版本保存与导入导出 |
| 会话与工作区 | 多轮对话、文件输入、产物、事件轨迹与运行信息 |
| 定时任务 | 五段 Cron、时区、Agent 版本、执行记录、失败重试与结果通知 |
| 消息通道 | 飞书和 Webhook 触发入口 |
| Agent 小队与任务看板 | 角色绑定、任务分派与协作过程 |
| 工具与 MCP | 外部 API / MCP 接入及凭据管理 |
| Skills 与 Hooks | 文件夹 / ZIP 技能包、版本绑定，以及执行事件处理器 |
| 记忆库与向量查询 | 文档维护、语义检索与召回检查 |
| 评测与人工打标 | 日志评分、指定模型重放、人工审核与结果导出 |
| 空间与用量 | 成员角色、模型管理、调用消耗和空间隔离 |

## 快速部署

需要 Docker Compose v2、Node.js 18+，以及支持 Linux AMD64 容器的环境。推荐为开发环境预留至少 8 GB 容器内存；首次构建需要下载镜像、依赖和模型。

```bash
git clone https://github.com/wangjjayu001/meridian-agent.git
cd meridian-agent
node scripts/init-env.mjs
docker compose --env-file deploy/.env -f deploy/compose.yml up -d --build --wait --wait-timeout 300
```

打开 **http://127.0.0.1:5573**，注册首个管理员账号，然后在「空间配置 → 模型管理」接入自己的模型。发布包没有内置账号、模型密钥或业务数据；初始化脚本生成随机配置，已有文件不会覆盖。

登录页提供「以访客身份体验」。平台会自动初始化独立的访客空间，访客仅能访问该空间，不能创建或切换到其他空间。其他空间通过平台数据访问层新建的业务记录会复制到访客空间，并分配独立记录 ID；后续修改互不影响。文件、Skills 版本和记忆库文档会复制到访客目录。更新和删除操作不会反向同步。

```bash
# 查看服务状态
docker compose --env-file deploy/.env -f deploy/compose.yml ps

# 停止服务并保留数据
docker compose --env-file deploy/.env -f deploy/compose.yml stop
```

完整环境要求、备份、HTTPS 和开发说明见 [部署文档](docs/DEPLOYMENT.md)。GitHub Pages 仅能托管项目介绍页，完整平台仍需要后端、执行器和存储服务。

## 架构与目录

```text
Browser → Nginx / Vue → Spring Boot → FastAPI executor
                            │                │
                          MySQL       Milvus / files
                                          │
                                     etcd + MinIO
```

| 目录 | 内容 |
|---|---|
| frontend/ | Vue 3、TypeScript、Vite、Pinia 与原生配置界面 |
| backend/ | Java 17、Spring Boot、MyBatis-Plus、权限、调度与会话服务 |
| executor/ | Python、FastAPI、模型工具循环、MCP 与向量检索 |
| deploy/ | Dockerfile、七服务 Compose 与 Nginx |
| scripts/ | 无密钥的配置初始化脚本 |
| docs/ | 使用、部署和 Skills 文档 |
| site/ | 静态项目介绍页 |

产品名称集中在 `frontend/src/config/brand.ts`，起步模板和默认提示词在 `frontend/src/config/project.ts`。旧协议字段、内部包名和环境变量为兼容现有配置而保留。

## 当前能力边界

- Agent 循环由平台执行器实现，模型协议兼容不等于已集成官方 Codex / Claude 执行环境。
- 会话工作目录与进程管理不构成每会话独立容器的强隔离。
- Cron 调度基于单服务扫描与内存执行锁，关键写入流程仍需独立审批、幂等与恢复设计。
- Hooks 的超时与异常默认继续执行，Allow 字段不是严格白名单。
- 当前评测为平台日志评分、重放与人工审核；未将 Inspect、Ragas、Temporal 等未来适配计为已实现能力。
- 界面中标为“即将上线”的入口尚未实现；示例填入的只是草稿，需要真实配置模型、工具和材料。

## 参与和代码使用

提交 Issue 时请包含复现步骤、版本和脱敏日志；提交 PR 时说明变化与验证方式。不要提交 `.env`、token、运行数据或个人会话。

代码来源、第三方权利与再分发说明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。安全与配置问题见 [SECURITY.md](SECURITY.md)。
