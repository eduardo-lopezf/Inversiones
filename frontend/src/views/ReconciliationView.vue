<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import {
  api, asApiError, query, type ApiError, type Contract, type Portfolio, type Reconciliation, type ReconciliationItem,
} from '../api/client'
import { useCatalog } from '../catalog'
import ErrorNotice from '../components/ErrorNotice.vue'
import EvidenceUpload from '../components/EvidenceUpload.vue'
import FormField from '../components/FormField.vue'
import { day, decimal, money, today, toPlain } from '../format'
import { MARKET_NAMES, RECONCILIATION_NAMES } from '../ledger'

const { accounts, listings, load, loaded, alias, statement } = useCatalog()
const form = reactive({ account_id: '', as_of: today() })
const rows = ref<string[]>([])
const quantities = reactive<Record<string, string>>({})
const cash = reactive({ MXN: { total: '', available: '' }, USD: { total: '', available: '' } })
const contracts = ref<Contract[]>([])
const contractRows = ref<string[]>([])
const principals = reactive<Record<string, string>>({})
const unknown = ref<{ reference: string; principal: string }[]>([])
const currencies = ['MXN', 'USD'] as const
const evidence = ref<string[]>([])
const history = ref<Reconciliation[]>([])
const error = ref<ApiError | null>(null)
const listError = ref<ApiError | null>(null)
const busy = ref(false)
let latest = 0
// Posición de cada dato enviado, para mostrar su error junto al campo correcto
let sent = { listings: [] as string[], currencies: [] as string[], contracts: [] as string[] }

const pending = computed(() => listings.value.filter((l) => !rows.value.includes(l.id)))
const name = (id: string) => {
  const found = listings.value.find((l) => l.id === id)
  return found ? `${found.ticker} (${MARKET_NAMES[found.market]})` : ''
}
const ofAccount = computed(() => contracts.value.filter((c) => c.account_id === form.account_id))
const pendingContracts = computed(() => ofAccount.value.filter((c) => !contractRows.value.includes(c.id)))
const contractName = (id: string) => contracts.value.find((c) => c.id === id)?.alias ?? ''
const hasContracts = (account: string) => contracts.value.some((c) => c.account_id === account)
const wrong = (field: string) => error.value?.fields[field]
const wrongQuantity = (id: string) => wrong(`securities.${sent.listings.indexOf(id)}.quantity`)
const wrongPrincipal = (id: string) =>
  wrong(`contracts.${sent.contracts.indexOf(id)}.principal`) ?? wrong(`contracts.${sent.contracts.indexOf(id)}.contract_id`)
const wrongCash = (currency: string, field: string) => wrong(`cash.${sent.currencies.indexOf(currency)}.${field}`)

async function refreshHistory() {
  try {
    history.value = await api<Reconciliation[]>('GET', '/reconciliations')
    listError.value = null
  } catch (e) { listError.value = asApiError(e) }
}

/** Propone los ETF y contratos que el libro tiene en esa fecha, sin mostrar sus saldos: deben venir de la institución. */
async function suggest() {
  if (!form.account_id || !form.as_of) return
  const request = ++latest
  try {
    const [portfolio, active] = await Promise.all([
      api<Portfolio>('GET', `/portfolio${query(form)}`), api<Contract[]>('GET', `/contracts${query(form)}`),
    ])
    if (request !== latest) return
    const held = portfolio.positions.filter((p) => p.quantity !== '0').map((p) => p.listing_id)
    const typed = rows.value.filter((id) => quantities[id])
    rows.value = [...new Set([...held, ...typed])]
    const own = new Set(ofAccount.value.map((c) => c.id))
    contractRows.value = [...new Set([
      ...active.filter((c) => c.principal !== '0').map((c) => c.id),
      ...contractRows.value.filter((id) => principals[id] && own.has(id)),
    ])]
  } catch (e) { if (request === latest) error.value = asApiError(e) }
}
watch(form, suggest)
onMounted(async () => {
  refreshHistory()
  try {
    ;[, contracts.value] = await Promise.all([load(), api<Contract[]>('GET', '/contracts')])
    if (accounts.value.length === 1) form.account_id = accounts.value[0]!.id
  } catch (e) { error.value = asApiError(e) }
})

function add(event: Event) {
  const select = event.target as HTMLSelectElement
  if (select.value) rows.value.push(select.value)
  select.value = ''
}

function addContract(event: Event) {
  const select = event.target as HTMLSelectElement
  if (select.value) contractRows.value.push(select.value)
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
  const captured = contractRows.value.filter((id) => principals[id]?.trim())
    .map((id) => ({ contract_id: id, principal: toPlain(principals[id]!) }))
  sent = {
    listings: securities.map((s) => s.listing_id), currencies: observed.map((c) => c.currency),
    contracts: captured.map((c) => c.contract_id),
  }
  try {
    await api('POST', '/reconciliations', {
      ...form, securities, cash: observed, evidence_id: evidence.value[0] ?? null, contracts: captured,
      unknown_contracts: unknown.value.map((u) => ({ ...u, currency: 'MXN', principal: toPlain(u.principal) })),
    })
    for (const id of Object.keys(quantities)) delete quantities[id]
    for (const id of Object.keys(principals)) delete principals[id]
    unknown.value = []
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
  if (item.kind === 'SECURITY' || item.kind === 'CONTRACT_UNKNOWN') return item.difference !== '0'
  // Misma tolerancia que el servidor: un centavo
  return !['0', '0.01', '-0.01'].includes(item.difference)
}
const capture = (r: Reconciliation, item: ReconciliationItem) =>
  `/capturar${query({ cuenta: r.account_id, etf: item.listing_id ?? '', moneda: item.currency ?? '', fecha: r.as_of })}`
</script>

<template>
  <h1>Conciliar</h1>
  <p v-if="loaded && !accounts.length" class="notice warn">
    Primero agrega una cuenta en <RouterLink to="/catalogo">Cuentas y ETF</RouterLink>.
  </p>
  <form v-else class="card" @submit.prevent="submit">
    <p>Escribe lo que muestra {{ form.account_id ? statement(form.account_id) : 'tu institución' }} en esa fecha. Lo que dejes vacío y exista en tu registro aparecerá como diferencia.</p>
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

    <h2 v-if="listings.length">Títulos</h2>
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

    <template v-if="form.account_id">
      <h2>Contratos</h2>
      <small v-if="wrong('contracts')" class="bad">{{ wrong('contracts') }}</small>
      <div class="grid">
        <FormField
          v-for="row in contractRows" :key="row" v-slot="{ id, invalid }" :label="`Capital de ${contractName(row)}`"
          :error="wrongPrincipal(row)"
        >
          <input :id="id" v-model="principals[row]" inputmode="decimal" autocomplete="off" :aria-invalid="invalid" />
        </FormField>
        <FormField v-if="pendingContracts.length" v-slot="{ id }" label="Agregar otro contrato">
          <select :id="id" @change="addContract">
            <option value="">Elige un contrato</option>
            <option v-for="c in pendingContracts" :key="c.id" :value="c.id">{{ c.alias }}</option>
          </select>
        </FormField>
      </div>
      <small v-if="wrong('unknown_contracts')" class="bad">{{ wrong('unknown_contracts') }}</small>
      <div v-for="(u, n) in unknown" :key="n" class="grid">
        <FormField
          v-slot="{ id, invalid }" :label="`Contrato sin registrar ${n + 1}`"
          :error="wrong(`unknown_contracts.${n}.reference`)" hint="Una referencia corta, sin el número completo"
        >
          <input :id="id" v-model="u.reference" maxlength="60" autocomplete="off" :aria-invalid="invalid" required />
        </FormField>
        <FormField
          v-slot="{ id, invalid }" :label="`Su capital ${n + 1} (MXN)`" :error="wrong(`unknown_contracts.${n}.principal`)"
        >
          <input :id="id" v-model="u.principal" inputmode="decimal" autocomplete="off" :aria-invalid="invalid" required />
        </FormField>
        <div class="field">
          <button type="button" class="quiet" @click="unknown.splice(n, 1)">Quitar contrato sin registrar {{ n + 1 }}</button>
        </div>
      </div>
      <div v-if="unknown.length < 50" class="actions">
        <button type="button" class="quiet" @click="unknown.push({ reference: '', principal: '' })">
          Agregar un contrato que no tengo registrado
        </button>
      </div>
    </template>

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
          <tr><th>Concepto</th><th class="number">{{ statement(r.account_id) }}</th><th class="number">Tu registro</th>
            <th class="number">Diferencia</th><th><span class="hidden">Acciones</span></th></tr>
        </thead>
        <tbody>
          <tr v-for="(item, n) in r.items" :key="n" :class="{ 'wrong-row': differs(item) }">
            <th scope="row">{{ item.label }}</th>
            <td class="number">{{ item.observed === null ? 'Sin capturar' : show(item, item.observed) }}</td>
            <td class="number">{{ show(item, item.calculated) }}</td>
            <td class="number">{{ show(item, item.difference) }}</td>
            <td>
              <template v-if="differs(item)">
                <RouterLink v-if="item.contract_id" :to="{ path: '/contratos', query: { contrato: item.contract_id } }">
                  Revisar contrato
                </RouterLink>
                <template v-else-if="item.kind === 'CONTRACT_UNKNOWN'">
                  <RouterLink :to="{ path: '/contratos', query: { nuevo: r.account_id } }">Registrar contrato</RouterLink>
                  <small class="muted block">Después haz otra conciliación</small>
                </template>
                <template v-else>
                  <RouterLink :to="capture(r, item)">Registrar movimiento</RouterLink>
                  <RouterLink v-if="item.kind !== 'SECURITY' && hasContracts(r.account_id)" class="block" to="/contratos">
                    Registrar pago de un contrato
                  </RouterLink>
                </template>
              </template>
            </td>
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
