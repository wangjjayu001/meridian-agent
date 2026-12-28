# 记忆回放与电商治理

## 先看一个例子

问渠道治理 Agent “回放 DEMO-01，能否继续核价”。两张合成卡分别记录规格异常、运营复核。再问“DEMO-01 撤去 example-2，能否继续核价”。第二次查询只保留第一张卡，建议暂停核价。模拟撤证只改变当前检索，不删除文件。工作台「向量库查询」也可按业务发生时间、当时系统已知时间和证据编号做回放。

## 初始化隔离环境

1. 使用专门的测试空间。把空间 UUID 加入部署环境的 `CLOUDAI_PRIVATE_SPACE_IDS`，多个值用逗号分隔，重新创建 backend。确认正在运行的后端已读取该值，并用无敏感信息的测试记录检查访客不可见。该设置只阻止后续同步，既有镜像应单独检查。提供商、模型定义与凭据不再随新记录镜像。
2. 在该空间配置一个对话模型并新建空白知识库。记录模型引用、空间 UUID 和库 UUID。在本地运行 `python scripts/governance/example.py ./scratch-example SPACE_UUID STORE_UUID`，目标目录必须不存在。示例全部为合成数据，包括模拟的 Olist 表结构。
3. 通过平台上传生成的 `cards` 下两份 Markdown 文件，保留文件名、UTF-8 编码、内容和换行符。等待索引完成。核对服务器实际文件摘要与清单一致后，将生成的 `governance` 子树放到服务实际挂载的数据目录下，只安装本次新库对应的清单和快照。保持业务文件只对服务与管理用户可读。
4. 使用 PowerShell 7。把短期平台登录令牌放入进程环境 `MERIDIAN_TOKEN`，将 `CLOUDAI_PRIVATE_SPACE_IDS` 设为与后端一致的列表。初始化脚本通过平台 API 写入六个真实 Agent。它能校验本地声明，服务器镜像配置仍需单独核验。

```powershell
./scripts/governance/agents.ps1 -ApiBase https://example.org/api -SpaceId $space -StoreId $store -ModelRef $ref
```

5. 在新会话中发送下面的问题。核对平台事件的顺序为 `memory_search`、`commerce_check`、模型回复。若模型不可用，界面会明确标记只读工具结果，此类运行不得算作模型通过。

| 标识后缀 | 问法 | 合成样例期望 |
|---|---|---|
| channel | DEMO-01 规则推广试跑，有没有误伤 | A 退化，B 修正，禁止自动推广 |
| product | SKU 1 销量 | 2 件 |
| price | 销售价 100 元，立减 5 元 | 单券试算 95 元 |
| cost | 全期优惠合计 | 10 元，其中平台 7 元、商家 3 元 |
| store | 店铺 1 净额 | 87 元 |
| fulfillment | 成功退款多少，是否代表银行到账 | 3 元，缺少银行证据 |

六个标识以 `commerce-` 开头，使用单一只读库。平台限定工具链，模型只负责依据证据表述结果。只支持已实现的少量文本模式、单个自然月或全期。模型可以产生错误，业务使用前需核对工具输出。没有接入实时店铺、会员权益、银行、调价或解绑操作。

## 记忆如何生效

- 会话检查点按空间、用户、Agent 与会话分开，保存目标、近期限制和证据版本。压缩时缩短旧工具结果。原始对话仍受平台的会话保留策略约束。
- 明确输入“记住偏好：回答简短”使该用户在同一 Agent 的新会话复用偏好。“清除我的偏好”删除偏好记录。模型提出的经验仅作为待审记录，不会写入公共规则。旧 MEMORY.md 保留在原处，不自动注入。
- Java 后端生成可见文档清单。执行器每次调用会重新获取授权范围，检查库绑定、路径和清单摘要。用户隔离库仅创建者可访问。带时间参数的检索跳过未登记时间清单的库。
- 清单路径为 `governance/<space>/<store>.json`。每条事件的 id 对应 Markdown 文件名去掉扩展名。工单事件须按依赖拓扑排列，使用带时区时间。业务有效区间为 [valid_from, valid_to)，系统已知区间为 [recorded_at, replaced_at)。证据缺失、撤回、内容变化或临时移除均使依赖失效。修改知识后，审核新版本并重新生成清单。
- 精确工单优先，中文二元词 BM25 与 BGE 向量按倒数排名融合，常数 60，权重分别为 1 和 2。得分仅用于排序。向量异常时界面标明关键词降级。验证库另有个人信息、实时数字与会员权益的拒答规则。范围限制为单文件 5 MiB、合计 32,000,000 字节。大库需拆分并单独压测。
- `governance/<space>/<store>/commerce.json` 为离线月汇总，`cases.json` 保存引用事件的脱敏决策及独立标注的规则对照样例。用替换快照的方式刷新。规则比较只给出逐单变化，不写入生产规则。

## 模型与验收

可以使用平台已配置的兼容模型。可选的 Windows 脚本 `scripts/governance/start-provider.ps1` 在已登录 Codex CLI 的机器上启动本机适配器。先核对脚本中的模型名和 CLI 参数是否适用于本机。适配器只监听回环地址的 19573 端口，令牌在本机用户配置目录，禁止提交。调用会将选中的对话与证据交给所配置的模型处理，须遵守数据授权。远程执行器可将受控隧道映射到数据目录的 `providers/codex.sock`，仅固定地址 `http://meridian-cli.local/v1` 使用此 Unix socket。脚本不自动开放公网端口。

单元测试可在 executor 目录用 Python 3.12、httpx 运行，不依赖在线模型。

```sh
python -m unittest discover -s tests -v
```

部署后另测跨用户与跨空间访问、无依据问题、撤证传播、历史改判、访客镜像、前端渲染和模型断线。分别统计证据召回、工具准确率和回答准确率。将首次失败及每次重试独立留档，人工审核单列。生产回退时保留私有空间隔离，先停写入，避免旧镜像服务同步私有数据。

## 设计参考

[Claude Code 记忆](https://code.claude.com/docs/en/memory) 的分层加载、[LangGraph 回放](https://docs.langchain.com/oss/python/langgraph/use-time-travel) 的检查点、[Graphiti](https://github.com/getzep/graphiti) 的时间记录和 [Hindsight](https://github.com/hindsightai/hindsight) 的事实与经验分离为本实现提供了参考。测试关注点参考 [LongMemEval](https://arxiv.org/abs/2410.10813)。本仓库只包含本项目的实现和合成示例。
