<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { api, asApiError, type ApiError, type Order } from '../api/client'
import { decimal, moment, money, toPlain } from '../format'
import { CHECK_NAMES, isOpen, PROPOSAL_NAMES, SIDE_NAMES, STATUS_NAMES } from '../orders'
import ErrorNotice from './ErrorNotice.vue'
import FormField from './FormField.vue'
import OrderTerms from './OrderTerms.vue'

const props = defineProps<{ order: Order; account: string; statement: string }>()
const emit = defineEmits<{ changed: [Order]; approve: []; edit: []; stale: [] }>()

const error = ref<ApiError | null>(null)
const busy = ref(false)
const closing = ref(false)
const outcome = ref('cancelled')
const fill = reactive({ quantity: props.order.pending_quantity, price: props.order.limit_price })

const practice = computed(() => props.order.mode === 'practice')
const blocked = computed(() => props.order.issues.some((i) => i.blocking))
const placed = computed(() => props.order.status === 'captured' || props.order.status === 'partial')
const title = computed(() => `${SIDE_NAMES[props.order.side]} de ${decimal(props.order.quantity)} ${props.order.ticker}`)

async function act(action: string, body: unknown) {
  busy.value = true
  error.value = null
  try {
    const changed = await api<Order>('POST', `/orders/${props.order.id}/${action}`, body)
    closing.value = false
    fill.quantity = changed.pending_quantity
    emit('changed', changed)
  } catch (e) {
    error.value = asApiError(e)
    if (error.value.code === 'terms_changed' || error.value.code === 'wrong_status') emit('stale')
  } finally { busy.value = false }
}
const capture = () => act('capture', { terms_id: props.order.terms_id })
// Antes de capturarla nadie más la conoce: solo se puede cancelar
const close = () => act('close', { outcome: placed.value ? outcome.value : 'cancelled' })
const simulate = () => act('practice-fills', { quantity: toPlain(fill.quantity), price: toPlain(fill.price) })
</script>

<template>
  <article :class="['card', { practice }]" :aria-label="title">
    <div class="head">
      <h2>{{ title }}</h2>
      <span>
        <span v-if="practice" class="tag">Práctica</span>
        <span class="tag">{{ STATUS_NAMES[order.status] }}</span>
      </span>
    </div>
    <p class="muted">
      {{ order.prepared_by === 'user' ? 'La preparaste tú' : 'La preparó Claude' }} · {{ moment(order.prepared_at) }}
      <template v-if="order.proposal_kind">· {{ PROPOSAL_NAMES[order.proposal_kind] }}</template>
    </p>
    <p v-if="order.rationale">Motivo: {{ order.rationale }}</p>
    <OrderTerms :order="order" :account="account" />

    <p v-if="order.filled_quantity !== '0' || placed">
      Ejecutados {{ decimal(order.filled_quantity) }} de {{ decimal(order.quantity) }} títulos.
      <template v-if="order.reserved_cash !== '0'">Apartado: {{ money(order.reserved_cash, order.currency) }}.</template>
      <template v-if="order.reserved_quantity !== '0'">Apartados: {{ decimal(order.reserved_quantity) }} títulos.</template>
    </p>
    <p v-else-if="isOpen(order)" class="muted">
      Al ejecutarse quedarían {{ money(order.available_after.cash, order.currency) }} disponibles y
      {{ decimal(order.available_after.quantity) }} títulos.
    </p>
    <p v-if="order.needs_confirmation" class="notice warn">
      Comprueba en {{ statement }} qué pasó con esta orden y registra el resultado.
    </p>
    <ul v-if="order.issues.length && isOpen(order)" class="notice warn">
      <li v-for="i in order.issues" :key="i.code">{{ i.message }}</li>
    </ul>
    <div v-if="order.deviations.length" class="notice warn">
      <strong>Lo ejecutado difiere de lo que aprobaste</strong>
      <ul><li v-for="d in order.deviations" :key="d">{{ d }}</li></ul>
    </div>
    <details v-if="isOpen(order) && order.passed_checks.length">
      <summary>Reglas que cumple ({{ order.passed_checks.length }})</summary>
      <ul><li v-for="c in order.passed_checks" :key="c">{{ CHECK_NAMES[c] ?? c }}</li></ul>
    </details>

    <template v-if="order.can_capture">
      <p class="notice good">
        <template v-if="practice">Aprobada. En una orden real, ahora la capturarías en {{ statement }} con estos datos.</template>
        <template v-else>
          Aprobada. Captúrala en {{ statement }} con estos datos exactos, como orden con precio límite, y después indícalo aquí.
        </template>
      </p>
    </template>
    <ErrorNotice :error="error" />

    <form v-if="practice && placed" @submit.prevent="simulate">
      <h3>Simular la ejecución</h3>
      <div class="grid">
        <FormField v-slot="{ id, invalid }" label="Títulos ejecutados" :error="error?.fields.quantity">
          <input :id="id" v-model="fill.quantity" inputmode="numeric" required :aria-invalid="invalid" />
        </FormField>
        <FormField v-slot="{ id, invalid }" label="Precio de ejecución" :error="error?.fields.price">
          <input :id="id" v-model="fill.price" inputmode="decimal" required :aria-invalid="invalid" />
        </FormField>
      </div>
      <button :disabled="busy">Simular</button>
    </form>

    <div v-if="closing" class="actions">
      <select v-if="placed" v-model="outcome" aria-label="Resultado">
        <option value="cancelled">Se canceló</option>
        <option value="rejected">La rechazaron</option>
        <option value="expired">Venció</option>
      </select>
      <span v-if="placed && !practice">Esto no la cancela en {{ statement }}. Hazlo allá primero.</span>
      <button type="button" :disabled="busy" @click="close">{{ placed ? 'Cerrar la orden' : 'Sí, cancelarla' }}</button>
      <button type="button" class="quiet" @click="closing = false">Volver</button>
    </div>
    <div v-else class="actions">
      <button v-if="order.status === 'prepared'" type="button" :disabled="blocked" @click="emit('approve')">Aprobar…</button>
      <button v-if="order.can_capture" type="button" :disabled="busy" @click="capture">
        {{ practice ? 'Simular la captura' : `Ya la capturé en ${statement}` }}
      </button>
      <RouterLink v-if="!practice && (placed || (!isOpen(order) && order.approved_at))" :to="`/capturar?orden=${order.id}`">
        Registrar ejecución
      </RouterLink>
      <button v-if="order.status === 'prepared' || order.status === 'approved'" type="button" class="quiet" @click="emit('edit')">
        Cambiar
      </button>
      <button v-if="isOpen(order)" type="button" class="quiet" @click="closing = true">
        {{ placed ? 'No se ejecutó completa' : 'Cancelar orden' }}
      </button>
    </div>
  </article>
</template>
