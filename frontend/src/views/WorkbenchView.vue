<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
            <button
              v-if="meta.key === 'risk_basis'"
              class="link"
              type="button"
              :data-testid="`snapshot-${row.id}`"
              @click="openSnapshot(row)"
            >
              查看快照
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <!-- 数据汇总受理资料：关联风险汇总依据 -->
    <section v-if="meta.key === 'data_summary'" class="link-basis-section">
      <h3>关联风险汇总依据</h3>
      <p class="section-hint">受理资料时按所见评级单确认汇总；已撤回的依据无法关联或核销。</p>
      <form class="link-basis-form" @submit.prevent="submitLink">
        <label class="filter-item">
          <span>汇总报表ID</span>
          <input v-model="linkForm.summaryId" inputmode="numeric" data-testid="link-summary-id" />
        </label>
        <label class="filter-item">
          <span>风险依据ID</span>
          <input v-model="linkForm.basisId" inputmode="numeric" data-testid="link-basis-id" />
        </label>
        <button class="btn primary" type="submit" :disabled="linking">关联依据</button>
      </form>
      <p v-if="linkMessage" class="link-message" :class="{ 'error-text': linkError }">{{ linkMessage }}</p>
    </section>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in createFieldList" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="requiredCreateFields.includes(field)" />
        </label>
        <p v-if="meta.key === 'risk_basis'" class="section-hint">
          提交后固化当前风险分级快照；编制期间若评级出现新版本将整体作废，需重新登记。
        </p>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 风险汇总依据快照：计数与纳入地块明细同版本对应 -->
    <div v-if="snapshotRow" class="modal-backdrop" data-testid="snapshot-modal">
      <div class="modal">
        <h3>依据 {{ snapshotRow['依据编号'] }} 风险快照</h3>
        <p class="section-hint">
          版本指纹：{{ snapshotRow['版本指纹'] }}<br />
          高风险 {{ snapshotRow['高风险计数'] }} · 中风险 {{ snapshotRow['中风险计数'] }} ·
          低风险 {{ snapshotRow['低风险计数'] }} · 纳入地块 {{ snapshotRow['纳入地块数'] }}
        </p>
        <p v-if="snapshotRow['撤回原因']" class="error-text">撤回原因：{{ snapshotRow['撤回原因'] }}</p>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr><th>关联地块</th><th>评级记录数</th><th>高风险</th><th>中风险</th><th>低风险</th></tr>
            </thead>
            <tbody>
              <tr v-for="detail in snapshotDetails" :key="String(detail['关联地块'])">
                <td>{{ detail['关联地块'] }}</td>
                <td>{{ detail['评级记录数'] }}</td>
                <td>{{ detail['高风险'] }}</td>
                <td>{{ detail['中风险'] }}</td>
                <td>{{ detail['低风险'] }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="page-actions">
          <button class="btn primary" type="button" @click="snapshotRow = null">关闭</button>
        </div>
      </div>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  getEntry,
  linkRiskBasisSummary,
  listEntries,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
// 风险汇总依据的编号/指纹/计数由后端快照生成，登记时不填这些计算字段。
const createFieldList = computed(() => meta.createFields ?? meta.fields)
const requiredCreateFields = computed(() => createFieldList.value.slice(0, 3))
const snapshotRow = ref<EntryRow | null>(null)
const linkForm = ref({ summaryId: '', basisId: '' })
const linking = ref(false)
const linkMessage = ref('')
const linkError = ref(false)

const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === (meta.statuses.includes('已确认') ? '已确认' : meta.statuses[meta.statuses.length - 1])).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

// 快照明细由后端随依据记录返回；类型上以宽松结构读取。
const snapshotDetails = computed<Record<string, string | number>[]>(() => {
  const details = (snapshotRow.value as unknown as { 地块明细?: Record<string, string | number>[] } | null)?.地块明细
  return details ?? []
})

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(createFieldList.value.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  let remark: string | undefined
  if (action === '撤回依据') {
    // 撤回必须留原因：审批页按原号核验撤回原因，无原因的撤回直接拦截。
    remark = window.prompt('请填写撤回原因（如漏收地块说明）')?.trim() || undefined
    if (!remark) {
      errorMessage.value = '撤回依据必须填写撤回原因'
      return
    }
  }
  try {
    const result = await applyAction(meta.key, Number(row.id), action, remark)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

async function openSnapshot(row: EntryRow) {
  try {
    snapshotRow.value = await getEntry(meta.key, Number(row.id))
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '快照读取失败'
  }
}

async function submitLink() {
  linking.value = true
  linkMessage.value = ''
  linkError.value = false
  const summaryId = Number(linkForm.value.summaryId)
  const basisId = Number(linkForm.value.basisId)
  if (!Number.isInteger(summaryId) || !Number.isInteger(basisId)) {
    linkMessage.value = '请填写有效的汇总报表ID和风险依据ID'
    linkError.value = true
    linking.value = false
    return
  }
  try {
    const result = await linkRiskBasisSummary(basisId, summaryId)
    linkMessage.value = result.message
    await reload()
  } catch (error) {
    linkError.value = true
    linkMessage.value = error instanceof Error ? error.message : '关联失败'
  } finally {
    linking.value = false
  }
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>

<style scoped>
.link-basis-section {
  background: #fff;
  border: 1px solid #e5e7eb;
  border-radius: 10px;
  padding: 18px 20px;
  margin: 18px 0;
}

.link-basis-section h3 {
  margin: 0 0 6px 0;
  font-size: 15px;
}

.section-hint {
  font-size: 12px;
  color: #6b7280;
  margin: 0 0 12px 0;
}

.link-basis-form {
  display: flex;
  gap: 12px;
  align-items: flex-end;
  flex-wrap: wrap;
}

.link-basis-form input {
  padding: 7px 10px;
  border: 1px solid #d1d5db;
  border-radius: 6px;
  font-size: 14px;
  width: 140px;
}

.link-message {
  font-size: 13px;
  margin: 10px 0 0 0;
  color: #16a34a;
}
</style>
