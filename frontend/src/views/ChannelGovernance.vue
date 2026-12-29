<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { Check, CircleDot, GitPullRequest, RotateCw, ShieldCheck } from 'lucide-vue-next'
import { http } from '@/api/http'
import Modal from '@/components/ui/Modal.vue'
import { useAuth } from '@/stores/auth'

interface Ticket {
  code: string
  kind: 'match' | 'price' | 'other'
  origin: string
  feedback: string
  region: string
  channel: string
  inside_sku: string
  outside_sku: string
  source_at: string
  annotations: { product?: string }
  dimensions: string[][]
}
interface Review {
  seq: number
  operation: string
  reason: string
  created: string
}
interface Diagnosis {
  ticket: Ticket
  tickets: Ticket[]
  state: string
  outcome: string
  actions: { key: string; label: string }[]
  labels: Record<string, string>
  reason: string
  reasons: string[]
  recommendation: string
  review: Review | null
  history: Review[]
  prices: { tier: string; amount: string; prior: string | null; difference: string | null; terms: Record<string, string> }[]
  route: string[]
}

const auth = useAuth()
const kinds = { match: '商品匹配错误', price: '价格错误', other: '其他问题' }
const data = ref<Diagnosis>()
const ticket = computed(() => data.value?.ticket)
const pending = ref(false)
const failure = ref('')
const editing = ref('')
const reason = ref('')
const detail = ref('')
const priceSection = ref<HTMLElement>()
const completed = computed(() => ['closed', 'escalated'].includes(data.value?.state || ''))
const conflict = computed(() => ticket.value?.dimensions.filter(row => row[2] !== row[3]).map(row => row[1]).join('、'))
const clock = (value: string) => new Date(value).toLocaleString('zh-CN', { hour12: false })

async function submit(action = 'get', code = ticket.value?.code || 'DEMO-P1') {
  if (pending.value) return
  pending.value = true
  failure.value = ''
  try {
    data.value = await http.post<Diagnosis>('/governance', {
      code, action, seq: data.value?.history.length || 0, reason: reason.value, detail: detail.value,
    }, { silent: true })
    editing.value = reason.value = detail.value = ''
    await nextTick()
    if (action === 'match') priceSection.value?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  } catch (err) {
    failure.value = err instanceof Error ? err.message : '请求失败，请刷新'
    editing.value = reason.value = detail.value = ''
    data.value = undefined
  } finally {
    pending.value = false
  }
}
function choose(action: string) {
  if (['attribute', 'product'].includes(action)) {
    editing.value = action
    reason.value = action === data.value?.recommendation ? data.value.reason : ''
    detail.value = ''
  } else void submit(action)
}
onMounted(() => submit())
</script>

<template>
  <div class="desk" :aria-busy="pending">
    <header>
      <div><h1>渠道治理工作台</h1><p>工单复核 · 本地数据平台 / 只记录复核结果，不会改动渠道商品</p></div>
      <button class="btn" :disabled="pending" @click="submit()"><RotateCw :size="14" /> 刷新工单</button>
    </header>
    <p v-if="failure" class="warn" role="alert">{{ failure }}，请刷新重新读取。</p>
    <p v-if="!data && pending" aria-live="polite">正在获取工单与复核记录…</p>
    <template v-if="data && ticket">
      <nav aria-label="切换工单">
        <button v-for="row in data.tickets" :key="row.code" :disabled="pending" :aria-pressed="row.code === ticket.code"
          @click="submit('get', row.code)">{{ kinds[row.kind] }} <small>{{ row.code }}</small></button>
      </nav>
      <div class="layout">
        <aside>
          <section>
            <div class="kicker">工单信息 <span>{{ ticket.origin }}</span></div>
            <h2>{{ ticket.code }} · {{ kinds[ticket.kind] }}</h2>
            <blockquote>{{ ticket.feedback }}</blockquote>
            <dl>
              <dt>反馈分类</dt><dd>渠道问题 / {{ kinds[ticket.kind] }}</dd>
              <dt>来源渠道</dt><dd>{{ ticket.channel }}</dd>
              <dt>请求环境</dt><dd>{{ ticket.region }} · 已脱敏</dd>
              <dt>商品</dt><dd>{{ ticket.annotations.product || '待确认' }}</dd>
              <dt>站内 SKU</dt><dd>{{ ticket.inside_sku }}</dd>
              <dt>渠道 SKU</dt><dd>{{ ticket.outside_sku }}</dd>
            </dl>
            <p class="source">来源记录<br />{{ ticket.source_at }}</p>
          </section>
          <section>
            <h3>工单诊断进度记录</h3>
            <ol>
              <li><CircleDot :size="14" /> 反馈分类 · {{ kinds[ticket.kind] }}</li>
              <li v-if="ticket.kind !== 'other'"><GitPullRequest :size="14" /> 初判 · {{ data.labels[data.recommendation] }}</li>
              <li v-for="event in data.history.slice().reverse()" :key="event.seq">
                <Check :size="14" /> {{ data.labels[event.operation] }}
                <p v-if="event.reason !== data.labels[event.operation]">{{ event.reason }}</p>
                <small>本人 · {{ clock(event.created) }} · #{{ event.seq }}</small>
              </li>
            </ol>
          </section>
        </aside>
        <article>
          <div class="route"><template v-for="(stage,i) in data.route" :key="stage"><span v-if="i">›</span>{{ stage }}</template></div>
          <section v-if="ticket.kind !== 'other'">
            <div class="line"><h2>关联问题分析</h2><span class="badge" :class="{ amber: conflict && !data.review }">
              {{ data.review ? '已复核 · ' + data.labels[data.review.operation] : conflict ? conflict + '冲突' : '未见冲突' }}</span></div>
            <p>建议{{ data.labels[data.recommendation] }} · {{ data.reason }}</p>
            <table>
              <thead><tr><th>维度</th><th>核对项</th><th>站内商品</th><th>渠道商品</th><th>结论</th></tr></thead>
              <tbody>
                <tr v-for="row in ticket.dimensions" :key="row[0]+row[1]" :class="{ mismatch: row[2] !== row[3] }">
                  <td v-for="(value,j) in row" :key="j">{{ value }}</td><td>{{ row[2] === row[3] ? '一致' : '冲突' }}</td>
                </tr>
              </tbody>
            </table>
            <p v-if="ticket.kind === 'price' && data.state === 'association'" class="hint">确认关联一致后，才可核对同一渠道 SKU 在该请求环境中的价格。</p>
          </section>
          <section v-if="data.prices.length" ref="priceSection">
            <div class="line"><h2>价格问题分析</h2><span class="badge">{{ ticket.region }} · {{ ticket.outside_sku }}</span></div>
            <p>对比反馈时与更新后的快照，单位为元。价格仅在这张工单内有效。</p>
            <table class="amount">
              <thead><tr><th>用户权益</th><th>反馈时</th><th>更新后</th><th>差额</th></tr></thead>
              <tbody><tr v-for="item in data.prices" :key="item.tier">
                <td>{{ item.tier }}</td><td>{{ item.prior ?? '缺失' }}{{ item.prior && item.tier !== '普通' ? ' *' : '' }}</td>
                <td><strong>{{ item.amount }}</strong></td><td>{{ item.difference ?? '不可比' }}</td>
              </tr></tbody>
            </table>
            <p v-if="data.prices.some(p => p.prior && p.tier !== '普通')" class="hint">* 由画面差额反推，未经独立快照核实。</p>
            <details><summary>查看到手价计算明细</summary>
              <p v-for="item in data.prices" :key="item.tier">{{ item.tier }} · 销售价 {{ item.terms['销售价'] }}
                <template v-for="(value,key) in item.terms" :key="key"><span v-if="key !== '销售价'"> − {{ key }} {{ value }}</span></template>
                = {{ item.amount }}
              </p>
            </details>
          </section>
          <section class="decision" aria-live="polite">
            <h3><ShieldCheck :size="17" /> {{ completed ? '本轮复核结果' : '运营确认' }}</h3>
            <p>{{ data.outcome }}</p>
            <div v-if="auth.can('agent:edit')" class="actions">
              <button v-for="a in data.actions" :key="a.key" class="btn" :data-action="a.key"
                :class="{ 'btn-primary': a.key === data.recommendation || a.key === 'ignore' }"
                :disabled="pending" @click="choose(a.key)">
                {{ a.label }}{{ a.key === data.recommendation ? '（推荐）' : '' }}
              </button>
            </div>
            <p v-else>当前账号仅可查看</p>
          </section>
        </article>
      </div>
      <Modal :open="!!editing" :title="data.labels[editing] + ' · 复核原因'" @close="editing = ''">
        <label>选择原因<select v-model="reason"><option disabled value="">请选择</option>
          <option v-for="r in data.reasons" :key="r">{{ r }}</option></select></label>
        <label v-if="reason === '其他'">原因说明<textarea v-model="detail" maxlength="240" placeholder="填写依据，请勿录入个人信息" /></label>
        <template #footer>
          <button class="btn" @click="editing = ''">取消</button>
          <button class="btn btn-primary" :disabled="pending || !reason || (reason === '其他' && !detail.trim())" @click="submit(editing)">确认并记录</button>
        </template>
      </Modal>
    </template>
  </div>
</template>

<style scoped>
.desk { max-width: 1440px; margin: auto; padding: 24px 28px 48px; font-size: 13px; line-height: 1.6; color: var(--text); }
header,.line,.kicker { display:flex; justify-content:space-between; align-items:center; gap:12px; }
h1,h2,h3,p,ol,dl,dd,blockquote { margin:0; }
h1 { font-size:21px; } h2 { font-size:16px; } h3 { display:flex; align-items:center; gap:6px; font-size:14px; }
p,dt,small,.kicker,.route { color:var(--text-3); } p { margin-top:5px; }
nav,.actions,.route { display:flex; gap:10px; flex-wrap:wrap; }
nav { border-bottom:1px solid var(--border); margin:18px 0; gap:20px; }
nav button { background:none; border:0; border-bottom:2px solid transparent; color:var(--text-2); padding:7px 0 10px; cursor:pointer; }
nav button[aria-pressed=true] { font-weight:600; border-color:var(--primary); color:var(--primary); }
nav small { margin-left:4px; font-size:11px; }
.layout { display:grid; grid-template-columns:minmax(260px,29%) 1fr; align-items:start; gap:18px; }
aside { position:sticky; top:14px; max-height:calc(100vh - 105px); overflow:auto; }
article { min-width:0; }
section { background:var(--bg-elev); border:1px solid var(--border); border-radius:12px; padding:18px 20px; margin-bottom:14px; overflow:auto; }
.route { font-size:12px; margin:0 0 12px 2px; }
.route span { color:var(--text-4); }
.kicker { margin-bottom:9px; font-size:12px; }
blockquote { padding:12px 14px; background:var(--bg-muted); border-radius:8px; margin:13px 0 18px; }
dl { display:grid; grid-template-columns:78px 1fr; row-gap:9px; }
.source,.hint { font-size:12px; margin-top:14px; }
.source { border-top:1px solid var(--border); padding-top:12px; }
ol { list-style:none; padding:0; }
li { position:relative; padding-left:21px; margin-top:12px; overflow-wrap:anywhere; }
li svg { position:absolute; top:3px; left:0; color:var(--primary); } li small { display:block; }
.badge { background:var(--bg-active); color:var(--primary-text); padding:3px 9px; border-radius:6px; font-size:12px; }
table { border-collapse:collapse; width:100%; margin-top:14px; font-variant-numeric:tabular-nums; white-space:nowrap; }
th,td { padding:8px 11px; border-bottom:1px solid var(--border); text-align:left; }
th { background:var(--bg-muted); font-size:12px; color:var(--text-3); font-weight:500; }
.mismatch,.amber,.warn { background:#fff4df; color:#974400; }
.amount td:not(:first-child),.amount th:not(:first-child) { text-align:right; }
details { margin-top:12px; } summary { cursor:pointer; color:var(--primary-text); }
.decision { border-left:3px solid var(--primary); } .decision p { color:var(--text-2); }
.actions { margin-top:14px; }
select,textarea { display:block; width:100%; padding:10px; margin:6px 0 14px; border:1px solid var(--border-strong); border-radius:6px; background:var(--bg-input); color:var(--text); }
.warn { padding:14px; }
@media(max-width:960px) { .layout { grid-template-columns:1fr; } aside { position:static; max-height:none; } .desk { padding:14px; } nav { gap:6px 12px; } }
</style>
