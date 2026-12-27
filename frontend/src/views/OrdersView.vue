<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api, asApiError, query, type ApiError, type Order, type OrderMode, type TradingSettings } from '../api/client'
import { useCatalog } from '../catalog'
import ApproveDialog from '../components/ApproveDialog.vue'
import ErrorNotice from '../components/ErrorNotice.vue'
import FormField from '../components/FormField.vue'
import OrderCard from '../components/OrderCard.vue'
import OrderForm from '../components/OrderForm.vue'
import ProposalCard from '../components/ProposalCard.vue'

const { accounts, listings, load, alias, statement } = useCatalog()
/** Al llegar desde el aviso de una aportación pendiente. */
const due = String(useRoute().query.aportacion ?? '')
const settings = ref<TradingSettings | null>(null)
const mode = ref<OrderMode>('practice')
const orders = ref<Order[]>([])
const cursor = ref<string | null>(null)
const approving = ref<Order | null>(null)
const editing = ref('')
const error = ref<ApiError | null>(null)
const ready = ref(false)
let latest = 0

const loadSettings = async () => { settings.value = await api<TradingSettings>('GET', '/trading-settings') }
async function fetchPage(next: string | null) {
  const request = ++latest
  try {
    const page = await api<{ items: Order[]; next_cursor: string | null }>(
      'GET', `/orders${query({ mode: mode.value, cursor: next ?? '' })}`)
    if (request !== latest) return
    orders.value = next ? [...orders.value, ...page.items] : page.items
    cursor.value = page.next_cursor
    error.value = null
  } catch (e) { if (request === latest) error.value = asApiError(e) }
}
/** Una orden cambia lo disponible y los límites de las demás, así que se vuelve a leer todo. */
async function refresh() {
  approving.value = null
  editing.value = ''
  await Promise.all([fetchPage(null), loadSettings().catch((e) => (error.value = asApiError(e)))])
}
watch(mode, () => { if (ready.value) { orders.value = []; refresh() } })
onMounted(async () => {
  try {
    await Promise.all([load(), loadSettings()])
    if (settings.value?.real_enabled) mode.value = 'real'
    await fetchPage(null)
    ready.value = true
  } catch (e) { error.value = asApiError(e) }
})
</script>

<template>
  <h1>Órdenes</h1>
  <ErrorNotice :error="error" />
  <template v-if="ready && settings">
    <p v-if="settings.paused" class="notice bad">
      <strong>Paro activo.</strong> No se puede preparar, aprobar ni capturar ninguna orden.
      <RouterLink to="/reglas">Ir a Reglas y límites</RouterLink>
    </p>
    <div class="grid">
      <FormField v-slot="{ id }" label="Ver">
        <select :id="id" v-model="mode"><option value="real">Órdenes reales</option><option value="practice">Práctica</option></select>
      </FormField>
    </div>
    <p v-if="mode === 'practice'" class="notice">
      <strong>Práctica.</strong> Nada de esto es real ni cambia tus cifras. Completa una compra y una venta para poder
      habilitar órdenes reales.
      Compra: {{ settings.practice.buy_done ? 'completa' : 'pendiente' }}. Venta:
      {{ settings.practice.sell_done ? 'completa' : 'pendiente' }}.
    </p>
    <p v-else>La aplicación no envía órdenes: tú capturas en tu institución las que apruebes.</p>

    <p v-if="mode === 'real' && !settings.real_enabled" class="notice warn">
      Las órdenes reales no están habilitadas. Revisa qué falta en <RouterLink to="/reglas">Reglas y límites</RouterLink>.
    </p>
    <p v-else-if="!settings.fees.length" class="notice warn">
      Primero registra la comisión de tu cuenta en <RouterLink to="/reglas">Reglas y límites</RouterLink>.
    </p>
    <template v-else-if="!settings.paused">
      <ProposalCard
        :key="`propuesta-${mode}`" :mode="mode" :settings="settings" :accounts="accounts" :account="due" @prepared="refresh"
      />
      <OrderForm :key="mode" :mode="mode" :settings="settings" :accounts="accounts" :listings="listings" @saved="refresh" />
    </template>

    <template v-for="o in orders" :key="o.id">
      <OrderForm
        v-if="editing === o.id" :mode="o.mode" :settings="settings" :accounts="accounts" :listings="listings" :order="o"
        @saved="refresh" @cancel="editing = ''"
      />
      <OrderCard
        v-else :order="o" :account="alias(o.account_id)" :statement="statement(o.account_id)"
        @changed="refresh" @stale="refresh" @approve="approving = o" @edit="editing = o.id"
      />
    </template>
    <p v-if="!orders.length" class="muted">Todavía no hay órdenes.</p>
    <button v-if="cursor" type="button" class="quiet" @click="fetchPage(cursor)">Ver más</button>
    <ApproveDialog
      v-if="approving" :key="approving.terms_id" :order="approving" :account="alias(approving.account_id)"
      @approved="refresh" @close="approving = null" @stale="fetchPage(null)"
    />
  </template>
</template>
