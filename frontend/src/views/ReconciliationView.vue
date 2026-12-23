<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import {
  api, asApiError, query, type ApiError, type Portfolio, type Reconciliation, type ReconciliationItem,
} from '../api/client'
import { useCatalog } from '../catalog'
import ErrorNotice from '../components/ErrorNotice.vue'
import EvidenceUpload from '../components/EvidenceUpload.vue'
import FormField from '../components/FormField.vue'
import { day, decimal, money, today, toPlain } from '../format'
import { MARKET_NAMES, RECONCILIATION_NAMES } from '../ledger'

const { accounts, listings, load, loaded, alias } = useCatalog()
const form = reactive({ account_id: '', as_of: today() })
const rows = ref<string[]>([])
const quantities = reactive<Record<string, string>>({})
const cash = reactive({ MXN: { total: '', available: '' }, USD: { total: '', available: '' } })
const currencies = ['MXN', 'USD'] as const
const evidence = ref<string[]>([])
const history = ref<Reconciliation[]>([])
const error = ref<ApiError | null>(null)
const listError = ref<ApiError | null>(null)
const busy = ref(false)
let latest = 0
// Posición de cada dato enviado, para mostrar su error junto al campo correcto
let sent: { listings: string[]; currencies: string[] } = { listings: [], currencies: [] }

const pending = computed(() => listings.value.filter((l) => !rows.value.includes(l.id)))
const name = (id: string) => {
  const found = listings.value.find((l) => l.id === id)
  return found ? `${found.ticker} (${MARKET_NAMES[found.market]})` : ''
}
const wrong = (field: string) => error.value?.fields[field]
const wrongQuantity = (id: string) => wrong(`securities.${sent.listings.indexOf(id)}.quantity`)
const wrongCash = (currency: string, field: string) => wrong(`cash.${sent.currencies.indexOf(currency)}.${field}`)

async function refreshHistory() {
  try {
    history.value = await api<Reconciliation[]>('GET', '/reconciliations')
    listError.value = null
  } catch (e) { listError.value = asApiError(e) }
}

/** Propone los ETF que el libro tiene en esa fecha, sin mostrar cuántos: ese dato debe venir de Bancanet. */
async function suggest() {
  if (!form.account_id || !form.as_of) return
  const request = ++latest
  try {
    const portfolio = await api<Portfolio>('GET', `/portfolio${query(form)}`)
    if (request !== latest) return
    const held = portfolio.positions.filter((p) => p.quantity !== '0').map((p) => p.listing_id)
    const typed = rows.value.filter((id) => quantities[id])
    rows.value = [...new Set([...held, ...typed])]
  } catch (e) { if (request === latest) error.value = asApiError(e) }
}
watch(form, suggest)
onMounted(async () => {
  refreshHistory()
  try {
    await load()
    if (accounts.value.length === 1) form.account_id = accounts.value[0]!.id
  } catch (e) { error.value = asApiError(e) }
})

function add(event: Event) {
  const select = event.target as HTMLSelectElement
  if (select.value) rows.value.push(select.value)
  select.value = ''
}

async function submit() {
  busy.value = true
  error.value = null
  const securities = rows.value.filter((id) => quantities[id]?.trim())
    .map((id) => ({ listing_id: id, quantity: toPlain(quantities[id]!) }))
  const observed = currencies.filter((c) => cash[c].total.trim() || cash[c].available.trim()).map((currency) => ({
    currency,
    ...(cash[currency].total.trim() ? { total: toPlain(cash[currency].total) } : {}),
    ...(cash[currency].available.trim() ? { available: toPlain(cash[currency].available) } : {}),
  }))
  sent = { listings: securities.map((s) => s.listing_id), currencies: observed.map((c) => c.currency) }
  try {
    await api('POST', '/reconciliations', {
      ...form, securities, cash: observed, evidence_id: evidence.value[0] ?? null,
    })
    for (const id of Object.keys(quantities)) delete quantities[id]
    for (const c of currencies) Object.assign(cash[c], { total: '', available: '' })
    evidence.value = []
    await refreshHistory()
  } catch (e) { error.value = asApiError(e) } finally { busy.value = false }
}

async function recalculate(id: string) {
  busy.value = true
  try {
    await api('POST', `/reconciliations/${id}/recalculate`)
    await refreshHistory()
  } catch (e) { listError.value = asApiError(e) } finally { busy.value = false }
}

const show = (item: ReconciliationItem, value: string | null) =>
  item.kind === 'SECURITY' ? decimal(value) : money(value, item.currency!)
const differs = (item: ReconciliationItem) => {
  if (item.kind === 'SECURITY') return item.difference !== '0'
  // Misma tolerancia que el servidor: un centavo
  return !['0', '0.01', '-0.01'].includes(item.difference)
}
const capture = (r: Reconciliation, item: ReconciliationItem) =>
  `/capturar${query({ cuenta: r.account_id, etf: item.listing_id ?? '', moneda: item.currency ?? '', fecha: r.as_of })}`
</script>

<template>
  <h1>Conciliar con Bancanet</h1>
  <p v-if="loaded && !accounts.length" class="notice warn">
    Primero agrega una cuenta en <RouterLink to="/catalogo">Cuentas y ETF</RouterLink>.
  </p>
  <form v-else class="card" @submit.prevent="submit">
    <p>Escribe lo que muestra Bancanet en esa fecha. Lo que dejes vacío y exista en tu registro aparecerá como diferencia.</p>
    <ErrorNotice :error="error" />
    <div class="grid">
      <FormField v-slot="{ id }" label="Cuenta" :error="wrong('account_id')">
        <select :id="id" v-model="form.account_id" required>
          <option v-for="a in accounts" :key="a.id" :value="a.id">{{ a.alias }}</option>
        </select>
      </FormField>
      <FormField v-slot="{ id, invalid }" label="Saldos a la fecha" :error="wrong('as_of')">
        <input :id="id" v-model="form.as_of" type="date" :max="today()" :aria-invalid="invalid" required />
      </FormField>
    </div>

    <h2>Títulos</h2>
    <small v-if="wrong('securities')" class="bad">{{ wrong('securities') }}</small>
    <div class="grid">
      <FormField v-for="row in rows" :key="row" v-slot="{ id, invalid }" :label="name(row)" :error="wrongQuantity(row)">
        <input :id="id" v-model="quantities[row]" inputmode="decimal" autocomplete="off" :aria-invalid="invalid" />
      </FormField>
      <FormField v-if="pending.length" v-slot="{ id }" label="Agregar otro ETF">
        <select :id="id" @change="add">
          <option value="">Elige un ETF</option>
          <option v-for="l in pending" :key="l.id" :value="l.id">{{ name(l.id) }}</option>
        </select>
      </FormField>
    </div>

    <h2>Efectivo</h2>
    <div class="grid">
      <template v-for="c in currencies" :key="c">
        <FormField v-slot="{ id, invalid }" :label="`Total ${c}`" :error="wrongCash(c, 'total')">
          <input :id="id" v-model="cash[c].total" inputmode="decimal" autocomplete="off" :aria-invalid="invalid" />
        </FormField>
        <FormField v-slot="{ id, invalid }" :label="`Disponible ${c} (opcional)`" :error="wrongCash(c, 'available')">
          <input :id="id" v-model="cash[c].available" inputmode="decimal" autocomplete="off" :aria-invalid="invalid" />
        </FormField>
      </template>
    </div>
    <EvidenceUpload v-model="evidence" :max="1" :error="wrong('evidence_id')" />
    <div class="actions"><button :disabled="busy">Comparar</button></div>
  </form>

  <ErrorNotice :error="listError" />
  <section v-for="r in history" :key="r.id" class="card" :aria-label="`Conciliación de ${alias(r.account_id)}`">
    <div class="head">
      <h2>{{ alias(r.account_id) }} al {{ day(r.as_of) }}</h2>
      <strong :class="r.status === 'balanced' ? 'good' : 'warn'">{{ RECONCILIATION_NAMES[r.status] }}</strong>
    </div>
    <p v-if="r.status === 'needs_review'">Después registraste un movimiento que afecta esta fecha. Recalcula para comprobarla.</p>
    <div class="scroll">
      <table>
        <thead>
          <tr><th>Concepto</th><th class="number">Bancanet</th><th class="number">Tu registro</th>
            <th class="number">Diferencia</th><th><span class="hidden">Acciones</span></th></tr>
        </thead>
        <tbody>
          <tr v-for="(item, n) in r.items" :key="n" :class="{ 'wrong-row': differs(item) }">
            <th scope="row">{{ item.label }}</th>
            <td class="number">{{ item.observed === null ? 'Sin capturar' : show(item, item.observed) }}</td>
            <td class="number">{{ show(item, item.calculated) }}</td>
            <td class="number">{{ show(item, item.difference) }}</td>
            <td><RouterLink v-if="differs(item)" :to="capture(r, item)">Registrar movimiento</RouterLink></td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="actions">
      <button v-if="r.status !== 'balanced'" type="button" :disabled="busy" @click="recalculate(r.id)">Recalcular</button>
      <a v-if="r.evidence_id" :href="`/api/v1/evidence/${r.evidence_id}`" download>Descargar evidencia</a>
    </div>
  </section>
</template>
