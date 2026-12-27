<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import {
  api, asApiError, query, type Account, type ApiError, type OrderMode, type Proposal, type ProposalKind, type TradingSettings,
} from '../api/client'
import { day, decimal, money, percent, toPlain } from '../format'
import { requestIds } from '../orders'
import ErrorNotice from './ErrorNotice.vue'
import FormField from './FormField.vue'
import ProposedOrders from './ProposedOrders.vue'

const props = defineProps<{ mode: OrderMode; settings: TradingSettings; accounts: Account[]; account?: string }>()
const emit = defineEmits<{ prepared: [] }>()

const candidates = computed(() => props.accounts.filter((a) => props.settings.rules.some((r) => r.account_id === a.id)))
const rulesOf = (id: string) => props.settings.rules.find((r) => r.account_id === id)
const first = candidates.value.find((a) => a.id === props.account) ?? candidates.value[0]
const form = reactive({
  account_id: first?.id ?? '', kind: 'CONTRIBUTION' as ProposalKind,
  amount: rulesOf(first?.id ?? '')?.contribution_amount ?? '',
})
const proposal = ref<Proposal | null>(null)
const error = ref<ApiError | null>(null)
const busy = ref(false)
const ids = requestIds()

const currency = computed(() => rulesOf(form.account_id)?.currency ?? 'MXN')
watch(() => form.account_id, (id) => { form.amount = rulesOf(id)?.contribution_amount ?? '' })
// Lo calculado con otros datos ya no aplica
watch(form, () => { proposal.value = null; error.value = null })

const fields = () => {
  const amount = form.kind === 'CONTRIBUTION' ? toPlain(form.amount) : ''
  return { account_id: form.account_id, kind: form.kind, mode: props.mode, ...(amount ? { amount } : {}) }
}
async function run(work: () => Promise<void>) {
  busy.value = true
  error.value = null
  try { await work() } catch (e) { error.value = asApiError(e) } finally { busy.value = false }
}
const calculate = () => run(async () => {
  proposal.value = null
  proposal.value = await api<Proposal>('GET', `/order-proposal${query(fields())}`)
})
const prepare = () => run(async () => {
  const body = fields()
  await api('POST', '/order-proposals', { request_id: ids.for(body), ...body })
  ids.done()
  proposal.value = null
  emit('prepared')
})
</script>

<template>
  <section :class="['card', { practice: mode === 'practice' }]" aria-labelledby="proposal-title">
    <h2 id="proposal-title">{{ mode === 'practice' ? 'Propuesta de práctica con tus reglas' : 'Propuesta con tus reglas' }}</h2>
    <p v-if="!candidates.length" class="muted">
      Define tu distribución objetivo en <RouterLink to="/reglas">Reglas y límites</RouterLink> para calcular qué órdenes te acercan a ella.
    </p>
    <template v-else>
      <form @submit.prevent="calculate">
        <div class="grid">
          <FormField v-slot="{ id, invalid }" label="Cuenta de la propuesta" :error="error?.fields.account_id">
            <select :id="id" v-model="form.account_id" :aria-invalid="invalid">
              <option v-for="a in candidates" :key="a.id" :value="a.id">{{ a.alias }}</option>
            </select>
          </FormField>
          <FormField v-slot="{ id }" label="Qué quieres hacer">
            <select :id="id" v-model="form.kind">
              <option value="CONTRIBUTION">Invertir una aportación</option>
              <option value="REBALANCE">Rebalancear con ventas</option>
            </select>
          </FormField>
          <FormField
            v-if="form.kind === 'CONTRIBUTION'" v-slot="{ id, invalid }" :label="`Importe a invertir (${currency})`"
            :error="error?.fields.amount"
          >
            <input :id="id" v-model="form.amount" inputmode="decimal" autocomplete="off" required :aria-invalid="invalid" />
          </FormField>
        </div>
        <button :disabled="busy">Calcular propuesta</button>
      </form>
      <ErrorNotice :error="error" />

      <div v-if="proposal" role="status">
        <h3>Distribución al {{ day(proposal.as_of) }}</h3>
        <div class="scroll">
          <table>
            <thead>
              <tr><th>ETF</th><th class="number">Actual</th><th class="number">Objetivo</th><th class="number">Valor</th>
                <th class="number">Falta o sobra</th></tr>
            </thead>
            <tbody>
              <tr v-for="a in proposal.allocation" :key="a.instrument_id">
                <th scope="row">{{ a.name }}</th>
                <td class="number">{{ percent(a.weight) }}</td>
                <td class="number">{{ percent(a.target) }}</td>
                <td class="number">{{ money(a.value, proposal.currency) }}</td>
                <td class="number">
                  {{ a.gap.startsWith('-') ? 'Sobran' : 'Faltan' }} {{ money(a.gap.replace('-', ''), proposal.currency) }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <ul v-if="proposal.notes.length" class="notice"><li v-for="n in proposal.notes" :key="n">{{ n }}</li></ul>
        <template v-if="proposal.orders.length">
          <h3>Órdenes que se prepararían</h3>
          <ProposedOrders :orders="proposal.orders" />
        </template>
        <template v-if="proposal.next_buys.length">
          <h3>Compras previstas después</h3>
          <ProposedOrders :orders="proposal.next_buys" />
        </template>
        <p>Sobrante: <strong>{{ money(proposal.leftover, proposal.currency) }}</strong></p>
        <p v-if="proposal.fx" class="muted">
          Tipo de cambio: {{ decimal(proposal.fx.rate) }} del {{ day(proposal.fx.date) }}, {{ proposal.fx.source }}.
        </p>
        <template v-if="proposal.orders.length">
          <p class="muted">Prepararlas no las autoriza: después apruebas cada una por separado.</p>
          <button type="button" :disabled="busy" @click="prepare">Preparar estas órdenes</button>
        </template>
      </div>
    </template>
  </section>
</template>
