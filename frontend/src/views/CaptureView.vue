<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, asApiError, type ApiError, type Draft, type Transaction } from '../api/client'
import { useCatalog } from '../catalog'
import DraftPreview from '../components/DraftPreview.vue'
import ErrorNotice from '../components/ErrorNotice.vue'
import EvidenceUpload from '../components/EvidenceUpload.vue'
import FormField from '../components/FormField.vue'
import { correcting } from '../correction'
import { day, today } from '../format'
import { buildInput, emptyForm, MARKET_NAMES, TYPE_NAMES, toForm, typesFor, visibleFields, type Field } from '../ledger'

const router = useRouter()
const { accounts, listings, load, loaded } = useCatalog()
const original = correcting.value
const form = reactive(original ? toForm(original) : emptyForm())
const evidence = ref<string[]>(original?.evidence_ids ?? [])
if (!original) {
  // Datos que llegan desde una diferencia de conciliación
  const { cuenta, etf, moneda, fecha } = useRoute().query
  if (typeof cuenta === 'string') form.account_id = cuenta
  if (typeof etf === 'string') form.listing_id = etf
  if (moneda === 'MXN' || moneda === 'USD') form.currency = moneda
  if (typeof fecha === 'string') { form.trade_date = fecha; form.type = typeof etf === 'string' ? 'BUY' : 'DIVIDEND' }
}
const reason = ref('')
const onlyReverse = ref(false)
const draft = ref<Draft | null>(null)
const error = ref<ApiError | null>(null)
const done = ref('')
const busy = ref(false)

const listing = computed(() => listings.value.find((l) => l.id === form.listing_id))
const visible = computed(() => new Set<Field>(visibleFields(form, listing.value?.currency)))
const types = typesFor(original)
// En una corrección, los errores del reemplazo llegan con prefijo
const wrong = (field: string) => error.value?.fields[field] ?? error.value?.fields[`replacement.${field}`]
const opening = computed(() => form.type === 'OPENING')
// La fecha de contratación sale de las condiciones
const fixedDate = computed(() => form.type === 'PLACEMENT')

const amountLabels: Partial<Record<string, string>> = {
  OPENING: 'Efectivo inicial (opcional)', DIVIDEND: 'Dividendo bruto', FX_CONVERSION: 'Importe entregado',
}
const texts = computed<{ field: Field; label: string; hint?: string }[]>(() => [
  { field: 'quantity', label: opening.value ? 'Títulos que ya tienes' : 'Títulos' },
  { field: 'unit_price', label: `Precio por título${listing.value ? ` (${listing.value.currency})` : ''}` },
  { field: 'opening_cost', label: 'Costo total (opcional)', hint: 'Déjalo vacío si no lo conoces' },
  { field: 'amount', label: amountLabels[form.type] ?? 'Importe' },
  { field: 'to_amount', label: 'Importe recibido' },
  { field: 'principal', label: form.type === 'REDEMPTION' ? 'Capital devuelto' : 'Capital' },
  { field: 'interest', label: form.type === 'REDEMPTION' ? 'Interés bruto (opcional)' : 'Interés bruto' },
  { field: 'fee', label: 'Comisión (opcional)' },
  { field: 'vat', label: 'IVA (opcional)' },
  { field: 'withholding', label: 'Retención (opcional)' },
  { field: 'fx_to_base', label: 'Tipo de cambio (MXN por USD)' },
  { field: 'fx_source', label: 'Fuente del tipo de cambio', hint: 'Por ejemplo, Bancanet' },
  { field: 'split_from', label: 'Por cada… títulos' },
  { field: 'split_to', label: 'Recibes… títulos' },
])

onMounted(async () => {
  try {
    await load()
    if (!form.account_id && accounts.value.length === 1) form.account_id = accounts.value[0]!.id
  } catch (e) { error.value = asApiError(e) }
})
onUnmounted(() => (correcting.value = null))

async function attempt(action: () => Promise<void>) {
  busy.value = true
  error.value = null
  try { await action() } catch (e) { error.value = asApiError(e) } finally { busy.value = false }
}

const preview = () => attempt(async () => {
  done.value = ''
  const input = {
    ...buildInput(form, listing.value?.currency),
    ...(evidence.value.length ? { evidence_ids: evidence.value } : {}),
  }
  draft.value = original
    ? await api<Draft>('POST', `/transactions/${original.id}/corrections`, {
        reason: reason.value, replacement: onlyReverse.value ? null : input,
      })
    : await api<Draft>('POST', '/transaction-drafts', input)
})

async function back() {
  const id = draft.value?.id
  draft.value = null
  // Si no se puede descartar, vence solo en 24 horas
  if (id) await api('DELETE', `/transaction-drafts/${id}`).catch(() => {})
}

const confirm = (acceptDuplicates: boolean) => attempt(async () => {
  await api<Transaction>('POST', `/transaction-drafts/${draft.value!.id}/confirm`, {
    accept_duplicates: acceptDuplicates,
  })
  draft.value = null
  if (original) { await router.push('/movimientos'); return }
  done.value = `${TYPE_NAMES[form.type]} registrada en el libro`
    .replace(/^(Saldo inicial|Dividendo|Impuesto|Depósito|Retiro|Cambio de divisa|Split) registrada/, '$1 registrado')
  evidence.value = []
  Object.assign(form, { ...emptyForm(), account_id: form.account_id, type: form.type, trade_date: form.trade_date })
})
</script>

<template>
  <h1>{{ original ? 'Corregir movimiento' : 'Capturar movimiento' }}</h1>
  <p v-if="original">
    El original del {{ day(original.trade_date) }}<template v-if="original.contract_alias">, de
    {{ original.contract_alias }},</template> se conserva y se cancela con una reversa.
  </p>
  <p v-if="done" role="status" class="notice good">{{ done }}</p>
  <ErrorNotice :error="error" />

  <p v-if="loaded && !accounts.length" class="notice warn">
    Primero agrega una cuenta en <RouterLink to="/catalogo">Cuentas y ETF</RouterLink>.
  </p>
  <DraftPreview v-else-if="draft" :draft="draft" :busy="busy" @confirm="confirm" @back="back" />
  <form v-else class="card" @submit.prevent="preview">
    <template v-if="original">
      <FormField v-slot="{ id, invalid }" label="Motivo de la corrección" :error="error?.fields.reason">
        <input :id="id" v-model="reason" :aria-invalid="invalid" minlength="3" maxlength="500" required />
      </FormField>
      <label class="check">
        <input v-model="onlyReverse" type="checkbox" /> El movimiento no existió: solo cancelarlo
      </label>
    </template>

    <div v-if="!onlyReverse" class="grid">
      <FormField v-slot="{ id }" label="Cuenta" :error="wrong('account_id')">
        <select :id="id" v-model="form.account_id" required :disabled="Boolean(original)">
          <option v-for="a in accounts" :key="a.id" :value="a.id">{{ a.alias }}</option>
        </select>
      </FormField>
      <FormField v-slot="{ id }" label="Tipo de movimiento">
        <select :id="id" v-model="form.type">
          <option v-for="[type, name] in types" :key="type" :value="type">{{ name }}</option>
        </select>
      </FormField>
      <FormField
        v-slot="{ id, invalid }" label="Fecha de operación" :error="wrong('trade_date')"
        :hint="fixedDate ? 'Se cambia en las condiciones del contrato' : undefined"
      >
        <input
          :id="id" v-model="form.trade_date" type="date" :max="today()" :aria-invalid="invalid" :disabled="fixedDate"
          required
        />
      </FormField>
      <FormField
        v-if="visible.has('settlement_date')" v-slot="{ id, invalid }" label="Fecha de liquidación (opcional)"
        :error="wrong('settlement_date')" hint="Vacía significa el mismo día"
      >
        <input :id="id" v-model="form.settlement_date" type="date" :aria-invalid="invalid" />
      </FormField>
      <FormField
        v-if="visible.has('listing_id')" v-slot="{ id, invalid }" :label="opening ? 'ETF (opcional)' : 'ETF'"
        :error="wrong('listing_id')"
      >
        <select :id="id" v-model="form.listing_id" :aria-invalid="invalid" :required="!opening">
          <option value="">{{ opening ? 'Solo efectivo' : 'Elige un ETF' }}</option>
          <option v-for="l in listings" :key="l.id" :value="l.id">
            {{ l.ticker }} · {{ MARKET_NAMES[l.market] }} · {{ l.name }}
          </option>
        </select>
      </FormField>
      <template v-for="t in texts" :key="t.field">
        <FormField
          v-if="visible.has(t.field)" v-slot="{ id, invalid, describedby }" :label="t.label" :hint="t.hint"
          :error="wrong(t.field)"
        >
          <input
            :id="id" v-model="form[t.field]" :inputmode="t.field === 'fx_source' ? 'text' : 'decimal'"
            :aria-invalid="invalid" :aria-describedby="describedby" autocomplete="off"
          />
        </FormField>
        <FormField
          v-if="(t.field === 'amount' && visible.has('currency')) || (t.field === 'to_amount' && visible.has('to_currency'))"
          v-slot="{ id }" :label="t.field === 'amount' ? 'Moneda' : 'Moneda recibida'"
          :error="wrong(t.field === 'amount' ? 'currency' : 'to_currency')"
        >
          <select :id="id" v-model="form[t.field === 'amount' ? 'currency' : 'to_currency']">
            <option>MXN</option><option>USD</option>
          </select>
        </FormField>
        <FormField
          v-if="t.field === 'fx_to_base' && visible.has('fx_date')" v-slot="{ id, invalid }"
          label="Fecha del tipo de cambio" :error="wrong('fx_date')"
        >
          <input :id="id" v-model="form.fx_date" type="date" :aria-invalid="invalid" />
        </FormField>
      </template>
      <FormField
        v-if="visible.has('scheduled_date')" v-slot="{ id, invalid }" label="Fecha programada (opcional)"
        :error="wrong('scheduled_date')" hint="La del calendario del contrato que cubre este pago"
      >
        <input :id="id" v-model="form.scheduled_date" type="date" :aria-invalid="invalid" />
      </FormField>
      <FormField v-slot="{ id }" label="Nota (opcional)" :error="wrong('note')">
        <input :id="id" v-model="form.note" maxlength="500" autocomplete="off" />
      </FormField>
    </div>
    <EvidenceUpload v-if="!onlyReverse" v-model="evidence" :max="10" :error="wrong('evidence_ids')" />
    <div class="actions">
      <button :disabled="busy">Ver efecto</button>
      <RouterLink v-if="original" to="/movimientos">Cancelar</RouterLink>
    </div>
  </form>
</template>
