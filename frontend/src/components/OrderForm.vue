<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { api, asApiError, type Account, type ApiError, type Order, type OrderMode, type TradingSettings } from '../api/client'
import type { ListedInstrument } from '../catalog'
import { money, plusDays, today } from '../format'
import { MARKET_NAMES } from '../ledger'
import { emptyOrder, requestIds, toTerms } from '../orders'
import ErrorNotice from './ErrorNotice.vue'
import FormField from './FormField.vue'

const props = defineProps<{
  mode: OrderMode; settings: TradingSettings; accounts: Account[]; listings: ListedInstrument[]; order?: Order
}>()
const emit = defineEmits<{ saved: [Order]; cancel: [] }>()

const start = () => {
  const o = props.order
  if (o) return { account_id: o.account_id, listing_id: o.listing_id, side: o.side, quantity: o.quantity,
    limit_price: o.limit_price, valid_until: o.valid_until < today() ? '' : o.valid_until }
  return { ...emptyOrder(), account_id: props.accounts.length === 1 ? props.accounts[0]!.id : '' }
}
const form = reactive(start())
const rationale = ref('')
const error = ref<ApiError | null>(null)
const busy = ref(false)
const ids = requestIds()

const currency = computed(() => props.listings.find((l) => l.id === form.listing_id)?.currency)
const usage = computed(() => props.settings.usage.find((u) => u.mode === props.mode))

async function save() {
  busy.value = true
  error.value = null
  try {
    if (props.order) emit('saved', await api<Order>('POST', `/orders/${props.order.id}/terms`, toTerms(form)))
    else {
      const body = { mode: props.mode, ...toTerms(form), ...(rationale.value.trim() ? { rationale: rationale.value.trim() } : {}) }
      const created = await api<Order>('POST', '/orders', { request_id: ids.for(body), ...body })
      ids.done()
      Object.assign(form, { ...emptyOrder(), account_id: form.account_id })
      rationale.value = ''
      emit('saved', created)
    }
  } catch (e) { error.value = asApiError(e) } finally { busy.value = false }
}
</script>

<template>
  <form :class="['card', { practice: mode === 'practice' }]" @submit.prevent="save">
    <h2>{{ order ? 'Cambiar la orden' : mode === 'practice' ? 'Preparar orden de práctica' : 'Preparar orden' }}</h2>
    <p v-if="order?.status === 'approved'" class="notice warn">Al cambiarla pierde tu aprobación y tendrás que darla de nuevo.</p>
    <p v-if="settings.limits && usage" class="muted">
      Máximo por orden: {{ money(settings.limits.max_order_mxn, 'MXN') }}. Te quedan
      {{ money(usage.left_month_mxn, 'MXN') }} este mes.
    </p>
    <div class="grid">
      <FormField v-slot="{ id, invalid }" label="Cuenta" :error="error?.fields.account_id">
        <select :id="id" v-model="form.account_id" required :aria-invalid="invalid">
          <option value="" disabled>Elige una cuenta</option>
          <option v-for="a in accounts" :key="a.id" :value="a.id">{{ a.alias }}</option>
        </select>
      </FormField>
      <FormField v-slot="{ id }" label="Operación">
        <select :id="id" v-model="form.side"><option value="BUY">Compra</option><option value="SELL">Venta</option></select>
      </FormField>
      <FormField v-slot="{ id, invalid }" label="ETF" :error="error?.fields.listing_id">
        <select :id="id" v-model="form.listing_id" required :aria-invalid="invalid">
          <option value="" disabled>Elige un ETF</option>
          <option v-for="l in listings" :key="l.id" :value="l.id">{{ l.ticker }} · {{ MARKET_NAMES[l.market] }} · {{ l.name }}</option>
        </select>
      </FormField>
      <FormField v-slot="{ id, invalid }" label="Títulos" :error="error?.fields.quantity">
        <input :id="id" v-model="form.quantity" inputmode="numeric" autocomplete="off" required :aria-invalid="invalid" />
      </FormField>
      <FormField
        v-slot="{ id, invalid, describedby }" :label="`Precio límite${currency ? ` (${currency})` : ''}`"
        :error="error?.fields.limit_price" :hint="form.side === 'BUY' ? 'Lo máximo que pagas por título' : 'Lo mínimo que aceptas por título'"
      >
        <input
          :id="id" v-model="form.limit_price" inputmode="decimal" autocomplete="off" required :aria-invalid="invalid"
          :aria-describedby="describedby"
        />
      </FormField>
      <FormField v-slot="{ id, invalid }" label="Vigente hasta (opcional)" hint="Vacía: hoy, o el lunes si es fin de semana" :error="error?.fields.valid_until">
        <input :id="id" v-model="form.valid_until" type="date" :min="today()" :max="plusDays(today(), 30)" :aria-invalid="invalid" />
      </FormField>
      <FormField v-if="!order" v-slot="{ id }" label="Motivo (opcional)" :error="error?.fields.rationale">
        <input :id="id" v-model="rationale" maxlength="500" autocomplete="off" />
      </FormField>
    </div>
    <ErrorNotice :error="error" />
    <div class="actions">
      <button :disabled="busy">{{ order ? 'Guardar cambios' : 'Preparar' }}</button>
      <button v-if="order" type="button" class="quiet" @click="emit('cancel')">Cancelar</button>
    </div>
  </form>
</template>
