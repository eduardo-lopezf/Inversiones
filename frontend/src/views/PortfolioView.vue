<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { api, asApiError, query, type ApiError, type Order, type PaymentCalendar, type Portfolio, type TradingSettings } from '../api/client'
import { useCatalog } from '../catalog'
import ErrorNotice from '../components/ErrorNotice.vue'
import FormField from '../components/FormField.vue'
import IncomeCard from '../components/IncomeCard.vue'
import { CONTRACT_STATUS } from '../contracts'
import { day, decimal, money, percent, today } from '../format'
import { MARKET_NAMES, RECONCILIATION_NAMES } from '../ledger'
import { SIDE_NAMES } from '../orders'

const { accounts, load, alias } = useCatalog()
const filters = reactive({ account_id: '', market: '', as_of: '' })
const data = ref<Portfolio | null>(null)
const error = ref<ApiError | null>(null)
const overdue = ref<PaymentCalendar['overdue']>([])
const due = ref<TradingSettings['contributions_due']>([])
const doubtful = ref<Order[]>([])
let latest = 0

const open = computed(() => data.value?.positions.filter((p) => p.quantity !== '0') ?? [])
const unreconciled = computed(() => data.value?.reconciliation.filter((r) => r.status !== 'balanced') ?? [])
const reconciled = computed(() => data.value?.reconciliation.filter((r) => r.status === 'balanced') ?? [])
const closed = computed(() => data.value?.positions.filter((p) => p.quantity === '0') ?? [])

async function refresh() {
  const request = ++latest
  try {
    const result = await api<Portfolio>('GET', `/portfolio${query(filters)}`)
    if (request === latest) { data.value = result; error.value = null }
  } catch (e) { if (request === latest) { data.value = null; error.value = asApiError(e) } }
}
watch(filters, refresh)
/** Una consulta automática al día. Si falla o no hay token, el portafolio se muestra con lo que haya. */
async function refreshFix() {
  if (localStorage.getItem('fx-refresh') === today()) return
  localStorage.setItem('fx-refresh', today())
  try {
    const { added } = await api<{ added: number }>('POST', '/fx-rates/refresh')
    if (added) await refresh()
  } catch { /* La actualización manual sí explica el error */ }
}
/** Lo vencido sin registrar se avisa siempre, sin importar la fecha o los filtros. */
async function loadOverdue() {
  try {
    overdue.value = (await api<PaymentCalendar>('GET', `/payment-calendar${query({ from: today(), to: today() })}`)).overdue
  } catch (e) { error.value = asApiError(e) }
}
async function loadOrderNotices() {
  try {
    const placed = (status: string) =>
      api<{ items: Order[] }>('GET', `/orders${query({ mode: 'real', status, limit: '200' })}`)
    const [settings, captured, partial] = await Promise.all([
      api<TradingSettings>('GET', '/trading-settings'), placed('captured'), placed('partial'),
    ])
    due.value = settings.contributions_due
    doubtful.value = [...captured.items, ...partial.items].filter((o) => o.needs_confirmation)
  } catch (e) { error.value = asApiError(e) }
}
onMounted(() => {
  // Al final: sus consultas retrasarían las cifras. Cada una muestra su propio error
  Promise.all([refresh(), loadOverdue()]).then(loadOrderNotices)
  refreshFix()
  load().catch((e) => (error.value = asApiError(e)))
})
</script>

<template>
  <h1>Portafolio</h1>
  <form class="card grid" @submit.prevent>
    <FormField v-slot="{ id }" label="Cuenta">
      <select :id="id" v-model="filters.account_id">
        <option value="">Todas</option>
        <option v-for="a in accounts" :key="a.id" :value="a.id">{{ a.alias }}</option>
      </select>
    </FormField>
    <FormField v-slot="{ id }" label="Mercado">
      <select :id="id" v-model="filters.market">
        <option value="">Todos</option>
        <option v-for="(name, code) in MARKET_NAMES" :key="code" :value="code">{{ name }}</option>
      </select>
    </FormField>
    <FormField v-slot="{ id }" label="A la fecha">
      <input :id="id" v-model="filters.as_of" type="date" :max="today()" />
    </FormField>
  </form>
  <ErrorNotice :error="error" />

  <template v-if="data">
    <div v-if="!data.complete" class="notice warn">
      <strong>Valor incompleto</strong>
      <p>Falta: {{ data.missing.join(', ') }}. El total solo suma lo que se puede valuar.</p>
      <RouterLink to="/catalogo#precios">Capturar precios</RouterLink>
    </div>
    <div v-if="overdue.length" class="notice warn">
      <strong>Pagos vencidos sin registrar</strong>
      <ul>
        <li v-for="i in overdue.slice(0, 5)" :key="i.contract_id + i.scheduled_date">
          {{ i.alias }}: {{ i.is_maturity ? 'vencimiento' : 'interés' }} del {{ day(i.scheduled_date) }}
        </li>
        <li v-if="overdue.length > 5">Y {{ overdue.length - 5 }} más</li>
      </ul>
      <p>No se dan por cobrados hasta que los registres.</p>
      <RouterLink to="/intereses">Ver pagos vencidos</RouterLink>
    </div>
    <div v-if="doubtful.length" class="notice warn">
      <strong>Órdenes por comprobar en tu institución</strong>
      <ul>
        <li v-for="o in doubtful.slice(0, 5)" :key="o.id">
          {{ SIDE_NAMES[o.side] }} de {{ decimal(o.quantity) }} {{ o.ticker }}, vigente hasta el {{ day(o.valid_until) }}
        </li>
        <li v-if="doubtful.length > 5">Y {{ doubtful.length - 5 }} más</li>
      </ul>
      <p>Registra lo que se ejecutó o ciérralas.</p>
      <RouterLink to="/ordenes">Ver órdenes</RouterLink>
    </div>
    <div v-if="due.length" class="notice">
      <strong>Ya toca tu aportación</strong>
      <ul>
        <li v-for="d in due" :key="d.account_id">
          {{ alias(d.account_id) }}: {{ money(d.amount, d.currency) }}, programada para el {{ day(d.due_date) }}.
          <RouterLink :to="`/ordenes?aportacion=${d.account_id}`">Calcular propuesta</RouterLink>
        </li>
      </ul>
      <p>Nada se prepara solo.</p>
    </div>
    <div v-if="unreconciled.length" class="notice warn">
      <strong>Cuentas sin conciliar</strong>
      <ul>
        <li v-for="r in unreconciled" :key="r.account_id">
          {{ r.alias }}: {{ RECONCILIATION_NAMES[r.status].toLowerCase() }}<template v-if="r.as_of"> al {{ day(r.as_of) }}</template>
        </li>
      </ul>
      <RouterLink to="/conciliar">Conciliar tus cuentas</RouterLink>
    </div>
    <p v-for="r in reconciled" :key="r.account_id" class="muted">{{ r.alias }} cuadra con lo que capturaste al {{ day(r.as_of!) }}.</p>
    <p v-if="!data.includes_cash" class="muted">Al filtrar por mercado no se incluyen el efectivo ni la renta fija.</p>

    <dl v-if="data.positions.length || data.cash.length || data.contracts.length" class="card grid figures">
      <div><dt>{{ data.complete ? 'Valor total' : 'Valor parcial' }}</dt><dd>{{ money(data.total_mxn, 'MXN') }}</dd></div>
      <template v-if="data.includes_cash">
        <div><dt>En ETF</dt><dd>{{ money(data.securities_mxn, 'MXN') }}</dd></div>
        <div><dt>En renta fija</dt><dd>{{ money(data.fixed_income_mxn, 'MXN') }}</dd></div>
        <div><dt>En efectivo</dt><dd>{{ money(data.cash_mxn, 'MXN') }}</dd></div>
      </template>
      <template v-if="data.positions.length">
        <div><dt>Costo de tus ETF</dt><dd>{{ money(data.cost_mxn, 'MXN') }}</dd></div>
        <div><dt>Ganancia no realizada</dt><dd>{{ money(data.unrealized_gain_mxn, 'MXN') }}</dd></div>
        <div><dt>Rendimiento</dt><dd>{{ percent(data.unrealized_return_pct) }}</dd></div>
      </template>
      <div v-if="data.fx">
        <dt>MXN por USD</dt>
        <dd>{{ decimal(data.fx.value) }}</dd>
        <small class="muted">{{ day(data.fx.date) }} · {{ data.fx.source }}</small>
        <small v-if="data.fx.stale" class="warn block">Más de 7 días</small>
      </div>
    </dl>

    <section v-if="open.length" class="card scroll" aria-labelledby="positions-title">
      <h2 id="positions-title">Posiciones al {{ day(data.as_of) }}</h2>
      <table>
        <thead>
          <tr><th>ETF</th><th>Cuenta</th><th class="number">Títulos</th><th class="number">Precio</th>
            <th class="number">Valor</th><th class="number">Costo</th><th class="number">Ganancia no realizada</th>
            <th class="number">Ganancia realizada</th></tr>
        </thead>
        <tbody>
          <tr v-for="p in open" :key="p.account_id + p.listing_id">
            <th scope="row">{{ p.ticker }} <span class="muted">{{ MARKET_NAMES[p.market] }}</span>
              <small class="muted block">{{ p.name }}</small></th>
            <td>{{ alias(p.account_id) }}</td>
            <td class="number">{{ decimal(p.quantity) }}</td>
            <td class="number">
              {{ p.price ? `${decimal(p.price.value)} ${p.currency}` : '—' }}
              <template v-if="p.price">
                <small class="muted block">{{ day(p.price.date) }}</small>
                <small class="muted block">{{ p.price.source }}</small>
                <small v-if="p.price.stale" class="warn block">Más de 7 días</small>
              </template>
            </td>
            <td class="number">
              {{ money(p.value_mxn, 'MXN') }}
              <small v-if="p.currency !== 'MXN'" class="muted block">{{ money(p.value, p.currency) }}</small>
            </td>
            <td class="number">
              {{ money(p.cost_mxn, 'MXN') }}
              <small v-if="p.currency !== 'MXN'" class="muted block">{{ money(p.cost, p.currency) }}</small>
            </td>
            <td class="number">
              {{ money(p.unrealized_gain_mxn, 'MXN') }}
              <small class="muted block">{{ percent(p.unrealized_return_pct) }}</small>
              <template v-if="p.currency !== 'MXN' && p.asset_effect_mxn !== null">
                <small class="muted block">Por el ETF: {{ decimal(p.asset_effect_mxn, 2) }}</small>
                <small class="muted block">Por el dólar: {{ decimal(p.fx_effect_mxn, 2) }}</small>
              </template>
            </td>
            <td class="number">
              {{ money(p.realized_gain_mxn, 'MXN') }}
              <template v-if="p.currency !== 'MXN' && p.realized_gain_mxn !== null && p.realized_gain_mxn !== '0'">
                <small class="muted block">Por el ETF: {{ decimal(p.realized_asset_effect_mxn, 2) }}</small>
                <small class="muted block">Por el dólar: {{ decimal(p.realized_fx_effect_mxn, 2) }}</small>
              </template>
            </td>
          </tr>
        </tbody>
      </table>
      <p class="muted">Un guion significa que falta el dato. El costo es promedio, incluye comisión e IVA y no es tu costo fiscal.</p>
    </section>

    <section v-if="data.exposure.length" class="card scroll" aria-labelledby="exposure-title">
      <h2 id="exposure-title">Exposición por ETF</h2>
      <table>
        <thead>
          <tr><th>ETF</th><th>Dónde lo tienes</th><th class="number">Valor</th><th class="number">Del total</th></tr>
        </thead>
        <tbody>
          <tr v-for="e in data.exposure" :key="e.instrument_id">
            <th scope="row">{{ e.name }}</th>
            <td>
              <span v-for="l in e.listings" :key="l.listing_id" class="block">
                {{ l.ticker }} · {{ MARKET_NAMES[l.market] }}: {{ money(l.value_mxn, 'MXN') }}
              </span>
            </td>
            <td class="number">{{ money(e.value_mxn, 'MXN') }}</td>
            <td class="number">{{ percent(e.share_pct) }}</td>
          </tr>
        </tbody>
      </table>
    </section>

    <section v-if="data.contracts.length" class="card scroll" aria-labelledby="contracts-title">
      <h2 id="contracts-title">Renta fija al {{ day(data.as_of) }}</h2>
      <table>
        <thead>
          <tr><th>Contrato</th><th>Cuenta</th><th>Estado</th><th>Vencimiento</th><th class="number">Capital</th>
            <th class="number">Interés devengado estimado</th></tr>
        </thead>
        <tbody>
          <tr v-for="c in data.contracts" :key="c.contract_id">
            <th scope="row">
              <RouterLink :to="{ path: '/contratos', query: { contrato: c.contract_id } }">{{ c.alias }}</RouterLink>
              <small class="muted block">{{ c.product }}</small>
            </th>
            <td>{{ alias(c.account_id) }}</td>
            <td :class="{ warn: c.status === 'overdue' }">{{ CONTRACT_STATUS[c.status] }}</td>
            <td class="nowrap">{{ day(c.maturity_date) }}</td>
            <td class="number">{{ money(c.principal, c.currency) }}</td>
            <td class="number muted">{{ money(c.accrued_interest, c.currency) }}</td>
          </tr>
        </tbody>
      </table>
      <p class="muted">El interés devengado es bruto y todavía no lo cobras: no se suma al total.</p>
    </section>

    <section v-if="data.cash.length" class="card scroll" aria-labelledby="cash-title">
      <h2 id="cash-title">Efectivo</h2>
      <table>
        <thead><tr><th>Cuenta</th><th class="number">Total</th><th class="number">Disponible</th>
          <th class="number">Valor en MXN</th></tr></thead>
        <tbody>
          <tr v-for="c in data.cash" :key="c.account_id + c.currency">
            <th scope="row">{{ alias(c.account_id) }}</th>
            <td class="number">{{ money(c.total, c.currency) }}</td>
            <td class="number">{{ money(c.available, c.currency) }}</td>
            <td class="number">{{ money(c.value_mxn, 'MXN') }}</td>
          </tr>
        </tbody>
      </table>
    </section>

    <section v-if="closed.length" class="card scroll" aria-labelledby="closed-title">
      <h2 id="closed-title">Posiciones cerradas</h2>
      <table>
        <thead><tr><th>ETF</th><th>Cuenta</th><th class="number">Ganancia realizada en MXN</th></tr></thead>
        <tbody>
          <tr v-for="p in closed" :key="p.account_id + p.listing_id">
            <th scope="row">{{ p.ticker }} · {{ MARKET_NAMES[p.market] }}</th><td>{{ alias(p.account_id) }}</td>
            <td class="number">{{ money(p.realized_gain_mxn, 'MXN') }}</td>
          </tr>
        </tbody>
      </table>
    </section>

    <IncomeCard v-if="data.positions.length" />

    <p v-if="!data.positions.length && !data.cash.length && !data.contracts.length" class="card">
      Aún no hay movimientos. Agrega tu <RouterLink to="/catalogo">cuenta y tus ETF</RouterLink> y
      <RouterLink to="/capturar">captura el saldo inicial</RouterLink>.
    </p>
  </template>
</template>
