# 会话交互协议

一个 Agent 可以返回可读的证据和当前允许的操作。平台只负责鉴权、固定组件渲染和提交。业务服务负责选择记录、复核规则、版本冲突和审计。启用方式为部署方登记，不需要修改导航或编写 Vue 页面。

## 开启和撤销

在后端和执行器共享的 `data/providers/panels.json` 中按空间、Agent 和版本登记。下面是随仓库提供的两种可选示例。

```json
{
  "SPACE_UUID": {
    "AGENT_UUID_1": {"version": 1, "store": "STORE_UUID", "provider": "facts", "role": "channel", "panel": "review"},
    "AGENT_UUID_2": {"version": 1, "store": "STORE_UUID", "provider": "facts", "role": "product", "panel": "recurrence"}
  }
}
```

每个 provider 对应受保护的 `data/providers/名称.json`，包含 space、agents（角色到 Agent ID）、可选 store、remote 和 token。服务端按固定名称连接内网 meridian-名称 的 8000 端口，或在 remote 模式下通过同目录下的同名 Unix 套接字连接。不得上传私有配置。知识库配置示例见[业务示例说明](MEMORY_GOVERNANCE.md)。

版本变化时需重新登记。删除对应绑定即可停用。访客、分享页、跨空间访问、非创建者和未登记版本无法打开。操作需要 Agent 编辑权限。页面只在用户进入交互时请求数据。若配置了知识库，还要确认只读关联、当前可见性与启用状态。

## 服务契约

客户端仅提交 item、action、revision 和 values。后端从会话及认证上下文确定用户和 Agent。执行器复查绑定，向服务的 `POST /panel` 发送如下数据。get 必须无副作用，任何写入必须由提供方重新校验允许的迁移及对象版本。拒绝陈旧提交时返回 HTTP 409 和 detail 字段。

```json
{"session":"SESSION_UUID","principal":1,"panel":"example","item":"","action":"get","revision":0,"values":{}}
```

响应示例

```json
{
  "title":"资料审核","description":"仅供演示","status":"待核对",
  "item":"item-1","items":[{"id":"item-1","label":"记录一"}],"revision":2,
  "blocks":[{"title":"依据","text":"请核实原始资料"},{"title":"差异","columns":["字段","原值","现值"],"rows":[["版本","A","B"]]}],
  "actions":[{"id":"return","label":"退回","fields":[{"key":"reason","label":"原因","required":true}]}]
}
```

只读分析令 actions 为空。表单可指定 choices、initial、required 和 when 条件。客户端将字段当纯文本处理，不能传入可执行脚本、HTML 或任意回调地址。服务端仍需验证字段与权限。会话 ID 用于追溯，业务记录隔离粒度由服务决定。例如复核按租户、操作者、工单共享进度，记录来源会话。这里没有冻结模型运行，后续回到对话时由 Agent 重新读取业务记录。
