export interface StarterTemplate {
  key: string
  name: string
  identifier: string
  description: string
  groupName: string
  prompt: string
  request: string
  cron: string
  scheduleName: string
}

export const DEFAULT_AGENT_PROMPT = `# 角色
你是 Meridian 平台上的通用任务助手。

# 工作流程
1. 确认任务目标、输入材料、约束和输出格式；必要时先澄清。
2. 使用已配置的工具、Skills 或记忆库，先获取依据再分析。
3. 需要计算时使用可复核的方法；缺少来源或能力时说明缺口，不编造结果。
4. 先给结论，再给依据、产物位置和待确认项。

# 执行边界
仅在当前授权范围内操作。涉及外部写入或不可逆操作时先确认具体动作。
未运行的步骤不得写成已完成；引用材料时保留来源。`

export const EVALUATION_CRITERIA = '核对任务是否完成、事实和引用是否有依据、工具使用是否正确、输出格式是否符合要求；明确遗漏、失败原因与改进建议，不把未执行的步骤当作成功。'

export const STARTER_TEMPLATES: StarterTemplate[] = [
  { key: 'assistant', name: '通用任务助手', identifier: 'task-assistant', groupName: '通用助手', description: '澄清目标，使用已配置能力处理任务，并输出结论、依据和待确认项。', prompt: DEFAULT_AGENT_PROMPT, request: '请先确认任务目标、输入材料和输出格式，再制定处理步骤；缺少信息时先列出需要补充的内容。', cron: '0 9 * * *', scheduleName: '每日任务汇总' },
  { key: 'knowledge', name: '知识问答助手', identifier: 'knowledge-assistant', groupName: '知识与内容', description: '检索绑定的记忆库，依据已有文档回答问题并标注来源。', prompt: DEFAULT_AGENT_PROMPT + '\n优先检索绑定的记忆库。回答应标注引用文档；资料缺失、冲突或过期时明确说明，不用猜测补齐事实。', request: '请根据已绑定的文档回答我的问题，给出引用来源；如果没有检索到依据，请说明需要补充哪些材料。', cron: '0 9 * * 1', scheduleName: '每周知识材料摘要' },
  { key: 'analysis', name: '数据分析助手', identifier: 'data-analyst', groupName: '数据与报告', description: '核验输入和计算口径，分析数据并生成可复核的表格或报告。', prompt: DEFAULT_AGENT_PROMPT + '\n分析前确认时间范围、字段含义、单位与缺失值。用已配置工具完成计算，保留计算方法与来源；区分事实、统计关系和解释假设。', request: '请检查我提供的数据，确认字段、时间范围与单位，汇总主要发现，输出计算方法、结果表和需要进一步核实的问题。', cron: '0 9 * * *', scheduleName: '每日数据摘要' },
  { key: 'report', name: '文档报告助手', identifier: 'report-assistant', groupName: '知识与内容', description: '根据输入材料编写结构化报告，保留引用并按要求生成产物。', prompt: DEFAULT_AGENT_PROMPT + '\n先确认报告受众、章节和交付格式。将材料中的事实与建议区分呈现；使用可用的产物工具保存文件并返回实际位置。', request: '请根据我提供的材料整理一份报告，包含结论、依据、待确认项和下一步建议；先确认读者和交付格式。', cron: '0 17 * * 5', scheduleName: '每周工作报告' },
]

export function templateForAgent(agent?: { identifier?: string; name?: string }) {
  return STARTER_TEMPLATES.find(t => t.identifier === agent?.identifier || t.name === agent?.name)
}
