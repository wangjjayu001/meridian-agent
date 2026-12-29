# 记忆回放与电商治理

## 会话中的可选交互

平台提供一套通用的[会话交互协议](SESSION_PANELS.md)。选择已绑定的 Agent，进入自己发起的网页会话，打开「交互」。渠道示例展示商品和规格、核价和人工确认。商品示例展示同款售后复发对照。两者共享渲染器。其他智能体保持原样。记录复核结论不会执行真实渠道操作。

在渠道治理 Agent 问“回放 DEMO-P1”，再问“DEMO-P1 撤去 example-2”，最后问“本轮 DEMO-P1”。前两问按业务时点、系统获知时点和证据依赖重放，最后一问读取当前账号的操作记录。移除证据仅影响该次检索。

## 配置数据源

1. 将隔离空间 UUID 加入后端 `CLOUDAI_PRIVATE_SPACE_IDS`，重建后端。确认访客没有访问权限。检查旧镜像，设置只约束后续同步。
2. 在 PostgreSQL 测试库中准备 `services/governance/schema.sql` 所需的 cn 和 br 数仓表。基础表就绪后还需执行服务目录里的 `interaction.sql`，用于审计来源与聚合售后记录。由管理员创建受限登录角色 meridian_facts 后执行脚本。只适用于指定测试库，其他数仓需先映射视图并替换脚本中的库名。运行账号可读取投影视图并追加 review 行。不得授予原交易表写权限。
3. 通过平台新建只读知识库和六个独立智能体。标识以 `commerce-` 开头，后缀为 channel、product、price、cost、store、fulfillment。绑定相同的单个只读库并配置对话模型。模型只接收读取结果。定时同步知识时，保留 concept.ref 文件名和 UTF-8 正文，数据库 SHA-256 与授权文档必须一致。
4. 在隔离测试库可用 `python scripts/governance/example.py ./scratch-example SPACE_UUID STORE_UUID` 生成本地合成样例。向测试库导入生成的 synthetic.sql，上传 cards 中的文件。该样例只验证工单与口径，交易分析需要另外准备交易数据。
5. 在服务目录安装 requirements.txt，挂载私密配置到 `/run/facts.json`，运行 `uvicorn api:app --host 0.0.0.0 --port 8000`。使用隔离网络的服务名 meridian-facts，不向公网发布。每个环境使用独立随机令牌和租户。以下占位值必须替换。

```json
{"database":{"host":"DB_HOST","dbname":"ecommerce_bench_v1","user":"meridian_facts","password":"DB_SECRET"},"sites":[{"tenant":"TENANT","token":"SERVICE_TOKEN"}]}
```

执行器单独挂载 `data/providers/facts.json`，不提供数据库密码。跨机时设置 remote 为 true，通过受控隧道连接 `data/providers/facts.sock`。数据库或通道中断时停止核验，不从历史会话或导出文件补数。

```json
{"remote":false,"space":"SPACE_UUID","store":"STORE_UUID","token":"SERVICE_TOKEN","agents":{"channel":"ID1","product":"ID2","price":"ID3","cost":"ID4","store":"ID5","fulfillment":"ID6"}}
```

## 按问题选择粒度

| 问法 | 证据与范围 |
|---|---|
| 单个指标口径、同组对比 | 按角色选取指标叶节点或同组父节点，按摘要校验后做混合检索 |
| 工单历史、会话本轮 | 分开查询 precedent 和 review，禁止拼接其他工单 |
| SH-编号售后复核 | 查申请、成功退款状态、原订单行，优惠先按行及出资方汇总 |
| 同款复发对照 | 回看申请前 30、60 或 90 天，排除本行，按同店与同渠道分组，售后按行去重 |
| 店铺、SKU、优惠成本 | 可限定渠道、等级、编号，按下单月或全期统计 |
| 履约与售后 | 退款按成功月，跨境履约按下单月，晚到率分母要求两日期齐全 |

六个标识以 `commerce-` 开头，使用单一只读库。平台限定工具链，模型只负责依据证据表述结果。只支持已实现的少量文本模式、单个自然月或全期。模型可以产生错误，业务使用前需核对工具输出。没有接入实时店铺、会员权益、银行、调价或解绑操作。

### 履约评价对照

例如「Olist SP 2018-03，晚到和按时的低分比例差多少」。下单月、州和样本域都必须明确。订单平均评分不超过 2 分计为低分，分母只含该组有评分订单。签收日或承诺日不全的订单单列。输出仅提供相关性线索。

## 记忆如何生效

- 会话检查点按空间、用户、Agent 与会话分开，保存目标、近期限制和证据版本。压缩时缩短旧工具结果。原始对话仍受平台的会话保留策略约束。
- 明确输入“记住偏好：回答简短”使该用户在同一 Agent 的新会话复用偏好。“清除我的偏好”删除偏好记录。模型提出的经验仅作为待审记录，不会写入公共规则。旧 MEMORY.md 保留在原处，不自动注入。
- Java 后端生成可见文档清单。执行器每次调用会重新获取授权范围，检查库绑定、路径和清单摘要。用户隔离库仅创建者可访问。带时间参数的检索跳过未登记时间清单的库。
- 清单路径为 `governance/<space>/<store>.json`。每条事件的 id 对应 Markdown 文件名去掉扩展名。工单事件须按依赖拓扑排列，使用带时区时间。业务有效区间为 [valid_from, valid_to)，系统已知区间为 [recorded_at, replaced_at)。证据缺失、撤回、内容变化或临时移除均使依赖失效。修改知识后，审核新版本并重新生成清单。
- 精确工单优先，中文二元词 BM25 与 BGE 向量按倒数排名融合，常数 60，权重分别为 1 和 2。得分仅用于排序。向量异常时界面标明关键词降级。验证库另有个人信息、实时数字与会员权益的拒答规则。范围限制为单文件 5 MiB、合计 32,000,000 字节。大库需拆分并单独压测。
- 规则变更在 trial 对照集上逐单回放，保留改对、改错与待审结果，禁止自动发布。

## 模型与验收

可以使用平台已配置的兼容模型。可选的 Windows 脚本 `scripts/governance/start-provider.ps1` 在已登录 Codex CLI 的机器上启动本机适配器。先核对脚本中的模型名和 CLI 参数是否适用于本机。适配器只监听回环地址的 19573 端口，令牌在本机用户配置目录，禁止提交。调用会将选中的对话与证据交给所配置的模型处理，须遵守数据授权。远程执行器可将受控隧道映射到数据目录的 `providers/codex.sock`，仅固定地址 `http://meridian-cli.local/v1` 使用此 Unix socket。脚本不自动开放公网端口。

单元测试可在 executor 目录用 Python 3.12、httpx 运行，不依赖在线模型。

```sh
python -m unittest discover -s tests -v
python -m unittest discover -s ../services/governance -v
```

部署后另测跨用户与跨空间访问、无依据问题、撤证传播、历史改判、访客镜像、前端渲染和模型断线。分别统计证据召回、工具准确率和回答准确率。将首次失败及每次重试独立留档，人工审核单列。生产回退时保留私有空间隔离，先停写入，避免旧镜像服务同步私有数据。

## 设计参考

[Claude Code 记忆](https://code.claude.com/docs/en/memory) 的分层加载、[LangGraph 回放](https://docs.langchain.com/oss/python/langgraph/use-time-travel) 的检查点、[Graphiti](https://github.com/getzep/graphiti) 的时间记录和 [Hindsight](https://github.com/hindsightai/hindsight) 的事实与经验分离为本实现提供了参考。测试关注点参考 [LongMemEval](https://arxiv.org/abs/2410.10813)。本仓库只包含本项目的实现和合成示例。
