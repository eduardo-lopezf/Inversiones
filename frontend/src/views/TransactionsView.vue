<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, asApiError, query, type ApiError, type Contract, type Transaction } from '../api/client'
import { useCatalog } from '../catalog'
import ErrorNotice from '../components/ErrorNotice.vue'
import FormField from '../components/FormField.vue'
import { correcting } from '../correction'
import { day, decimal, money } from '../format'
import { MARKET_NAMES, TYPE_NAMES } from '../ledger'

const router = useRouter()
const { accounts, instruments, listings, load, alias } = useCatalog()
const filters = reactive({ account_id: '', contract_id: '', instrument_id: '', listing_id: '', market: '', type: '', from: '', to: '' })
const { contrato } = useRoute().query
if (typeof contrato === 'string') filters.contract_id = contrato
const contracts = ref<Contract[]>([])
const items = ref<Transaction[]>([])
const cursor = ref<string | null>(null)
const error = ref<ApiError | null>(null)
const loading = ref(true)
let latest = 0

const exportUrl = computed(() => `/api/v1/transactions/export${query(filters)}`)
const security = (t: Transaction) => t.legs.find((leg) => leg.kind === 'SECURITY')

async function fetchPage(next: string | null) {
  const request = ++latest
  loading.value = true
  try {
    const page = await api<{ items: Transaction[]; next_cursor: string | null }>(
      'GET', `/transactions${query({ ...filters, cursor: next ?? '' })}`,
    )
    // Una respuesta atrasada no debe reemplazar a la de los filtros actuales
    if (request !== latest) return
    items.value = next ? [...items.value, ...page.items] : page.items
    cursor.value = page.next_cursor
    error.value = null
  } catch (e) { if (request === latest) error.value = asApiError(e) } finally {
    if (request === latest) loading.value = false
  }
}
watch(filters, () => fetchPage(null))
onMounted(() => {
  fetchPage(null)
  load().catch((e) => (error.value = asApiError(e)))
  api<Contract[]>('GET', '/contracts').then((found) => (contracts.value = found), (e) => (error.value = asApiError(e)))
})

function correct(t: Transaction) {
  correcting.value = t
  router.push('/capturar')
}
</script>

<template>
  <h1>Movimientos</h1>
  <form class="card grid" @submit.prevent>
    <FormField v-slot="{ id }" label="Cuenta">
      <select :id="id" v-model="filters.account_id">
        <option value="">Todas</option>
        <option v-for="a in accounts" :key="a.id" :value="a.id">{{ a.alias }}</option>
      </select>
    </FormField>
    <FormField v-if="contracts.length" v-slot="{ id }" label="Contrato">
      <select :id="id" v-model="filters.contract_id">
        <option value="">Todos</option>
        <option v-for="c in contracts" :key="c.id" :value="c.id">{{ c.alias }}</option>
      </select>
    </FormField>
    <FormField v-slot="{ id }" label="ETF">
      <select :id="id" v-model="filters.instrument_id">
        <option value="">Todos</option>
        <option v-for="i in instruments" :key="i.id" :value="i.id">{{ i.name }}</option>
      </select>
    </FormField>
    <FormField v-slot="{ id }" label="Listado">
      <select :id="id" v-model="filters.listing_id">
        <option value="">Todos</option>
        <option v-for="l in listings" :key="l.id" :value="l.id">{{ l.ticker }} · {{ MARKET_NAMES[l.market] }}</option>
      </select>
    </FormField>
    <FormField v-slot="{ id }" label="Mercado">
      <select :id="id" v-model="filters.market">
        <option value="">Todos</option>
        <option v-for="(name, code) in MARKET_NAMES" :key="code" :value="code">{{ name }}</option>
      </select>
    </FormField>
    <FormField v-slot="{ id }" label="Tipo">
      <select :id="id" v-model="filters.type">
        <option value="">Todos</option>
        <option v-for="(name, code) in TYPE_NAMES" :key="code" :value="code">{{ name }}</option>
      </select>
    </FormField>
    <FormField v-slot="{ id }" label="Desde"><input :id="id" v-model="filters.from" type="date" /></FormField>
    <FormField v-slot="{ id }" label="Hasta"><input :id="id" v-model="filters.to" type="date" /></FormField>
  </form>
  <ErrorNotice :error="error" />
  <p><a :href="exportUrl" download>Exportar estos movimientos a CSV</a></p>

  <div v-if="items.length" class="scroll card">
    <table>
      <thead>
        <tr><th>Fecha</th><th>Tipo</th><th>Cuenta</th><th>ETF o contrato</th><th class="number">Títulos</th>
          <th class="number">Efectivo</th><th>Nota</th><th><span class="hidden">Acciones</span></th></tr>
      </thead>
      <tbody>
        <tr v-for="t in items" :key="t.id" :class="{ struck: t.reversed_by_id || t.reverses_id }">
          <td class="nowrap">{{ day(t.trade_date) }}</td>
          <td>
            {{ TYPE_NAMES[t.type] }}
            <span v-if="t.reversed_by_id" class="tag">Cancelado</span>
            <span v-if="t.replaces_id" class="tag">Corrección</span>
          </td>
          <td>{{ alias(t.account_id) }}</td>
          <td><template v-if="security(t)">{{ security(t)!.ticker }} · {{ MARKET_NAMES[security(t)!.market!] }}</template><template v-else>{{ t.contract_alias }}</template></td>
          <td class="number">
            <template v-if="t.split_from">{{ decimal(t.split_from) }} → {{ decimal(t.split_to) }}</template>
            <template v-else-if="security(t) && security(t)!.quantity !== '0'">{{ decimal(security(t)!.quantity) }}</template>
          </td>
          <td class="number">
            <div v-for="(leg, n) in t.legs.filter((l) => l.kind === 'CASH')" :key="n" class="nowrap">
              {{ money(leg.amount, leg.currency!) }}
            </div>
          </td>
          <td class="note">
            {{ t.note }}
            <a v-for="(id, n) in t.evidence_ids" :key="id" :href="`/api/v1/evidence/${id}`" download class="nowrap block">
              Evidencia {{ n + 1 }}
            </a>
          </td>
          <td>
            <button v-if="t.type !== 'REVERSAL' && !t.reversed_by_id" type="button" class="quiet" @click="correct(t)">
              Corregir
            </button>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
  <p v-else-if="!loading && !error" class="muted">No hay movimientos con estos filtros.</p>
  <button v-if="cursor" type="button" :disabled="loading" @click="fetchPage(cursor)">Ver más</button>
</template>
