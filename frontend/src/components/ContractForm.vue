<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import {
  api, asApiError, type Account, type ApiError, type Contract, type Draft, type Product, type ScheduledPayment,
} from '../api/client'
import { PRODUCT_NAMES, toFraction, toPayments, toPercent, updateRows, type PaymentRow } from '../contracts'
import { today, toPlain } from '../format'
import DateList from './DateList.vue'
import DraftPreview from './DraftPreview.vue'
import ErrorNotice from './ErrorNotice.vue'
import EvidenceUpload from './EvidenceUpload.vue'
import FormField from './FormField.vue'
import PaymentTable from './PaymentTable.vue'

/** Con `contract` corrige sus condiciones; sin él registra uno nuevo. */
const props = defineProps<{ accounts: Account[]; contract?: Contract; accountId?: string }>()
const emit = defineEmits<{ saved: [contract: Contract]; cancel: [] }>()

const old = props.contract
const form = reactive({
  account_id: old?.account_id ?? props.accountId ?? (props.accounts.length === 1 ? props.accounts[0]!.id : ''),
  product: (old?.product ?? 'PRLV') as Product, alias: old?.alias ?? '', last4: old?.masked_number?.slice(-4) ?? '',
  principal: '', rate: old ? toPercent(old.terms.annual_rate) : '', start_date: old?.terms.start_date ?? '',
  maturity_date: old?.maturity_date ?? '', started: false, opening_date: '', note: '', reason: '',
  interest_basis: old?.terms.interest_basis ?? 360, withholding_basis: old?.terms.withholding_basis ?? 365,
})
const dates = ref<string[]>(old?.terms.payment_dates ?? [])
const rows = ref<PaymentRow[]>([])
const missing = ref<string[]>([])
const evidence = ref<string[]>([])
const draft = ref<Draft | null>(null)
const error = ref<ApiError | null>(null)
const busy = ref(false)
const calculated = ref(Boolean(old))
const stale = ref(false)

const wrong = (field: string) => error.value?.fields[field] ?? error.value?.fields[`terms.${field}`]
const conditions = computed(() => ({
  principal: toPlain(form.principal), annual_rate: toFraction(form.rate), start_date: form.start_date,
  interest_basis: form.interest_basis, withholding_basis: form.withholding_basis,
  opening_date: form.started ? form.opening_date : '',
}))
if (!old) {
  // Otras fechas de inicio o fin cambian todo el calendario; lo demás solo cambia los estimados
  watch(() => [form.product, form.start_date, form.maturity_date], () => { dates.value = []; stale.value = true })
  watch([conditions, dates], () => (stale.value = true), { flush: 'sync' })
}

async function attempt(action: () => Promise<void>) {
  busy.value = true
  error.value = null
  try { await action() } catch (e) { error.value = asApiError(e) } finally { busy.value = false }
}

const calculate = () => attempt(async () => {
  const { opening_date, ...rest } = conditions.value
  const found = await api<{ missing: string[]; items: ScheduledPayment[] }>('POST', '/contract-schedule', {
    product: form.product, currency: 'MXN', maturity_date: form.maturity_date, ...rest,
    ...(opening_date ? { opening_date } : {}), ...(dates.value.length ? { payment_dates: dates.value } : {}),
  })
  dates.value = found.items.map((item) => item.scheduled_date)
  rows.value = updateRows(rows.value, found.items)
  missing.value = found.missing
  calculated.value = true
  stale.value = false
})

const preview = () => attempt(async () => {
  const { principal, opening_date, ...rest } = conditions.value
  const terms = { ...rest, payment_dates: dates.value }
  const common = { alias: form.alias, terms, ...(form.last4 ? { last4: form.last4 } : {}) }
  draft.value = old
    ? await api<Draft>('POST', `/contracts/${old.id}/terms-drafts`, { ...common, reason: form.reason })
    : await api<Draft>('POST', '/contract-drafts', {
        ...common, account_id: form.account_id, product: form.product, currency: 'MXN', principal,
        payments: toPayments(rows.value), ...(opening_date ? { opening_date } : {}),
        ...(evidence.value.length ? { evidence_ids: evidence.value } : {}), ...(form.note ? { note: form.note } : {}),
      })
})

async function back() {
  const id = draft.value?.id
  draft.value = null
  // Si no se puede descartar, vence solo en 24 horas
  if (id) await api('DELETE', `/transaction-drafts/${id}`).catch(() => {})
}

const confirm = (acceptDuplicates: boolean) => attempt(async () => {
  const saved = await api<Contract>('POST', `/contract-drafts/${draft.value!.id}/confirm`, {
    accept_duplicates: acceptDuplicates,
  })
  emit('saved', saved)
})
const submit = () => (calculated.value && !stale.value ? preview() : calculate())
</script>

<template>
  <ErrorNotice :error="error" />
  <DraftPreview v-if="draft" :draft="draft" :busy="busy" @confirm="confirm" @back="back" />
  <form v-else class="card" @submit.prevent="submit">
    <template v-if="old">
      <p>Los pagos que ya registraste no cambian. Si cambias el inicio, también se corrige la fecha de contratación.</p>
      <FormField v-slot="{ id, invalid }" label="Motivo de la corrección" :error="wrong('reason')">
        <input :id="id" v-model="form.reason" :aria-invalid="invalid" minlength="3" maxlength="500" required />
      </FormField>
    </template>
    <div class="grid">
      <template v-if="!old">
        <FormField v-slot="{ id }" label="Cuenta" :error="wrong('account_id')">
          <select :id="id" v-model="form.account_id" required>
            <option v-for="a in accounts" :key="a.id" :value="a.id">{{ a.alias }}</option>
          </select>
        </FormField>
        <FormField v-slot="{ id }" label="Producto">
          <select :id="id" v-model="form.product">
            <option v-for="(name, code) in PRODUCT_NAMES" :key="code" :value="code">{{ name }}</option>
          </select>
        </FormField>
      </template>
      <FormField v-slot="{ id, invalid }" label="Nombre del contrato" :error="wrong('alias')" hint="Para reconocerlo">
        <input :id="id" v-model="form.alias" :aria-invalid="invalid" maxlength="60" autocomplete="off" required />
      </FormField>
      <FormField
        v-slot="{ id, invalid }" label="Últimos 4 caracteres (opcional)" :error="wrong('last4')"
        hint="Nunca captures el número completo"
      >
        <input :id="id" v-model="form.last4" :aria-invalid="invalid" maxlength="4" autocomplete="off" />
      </FormField>
      <FormField v-if="!old" v-slot="{ id, invalid }" label="Capital (MXN)" :error="wrong('principal')">
        <input :id="id" v-model="form.principal" inputmode="decimal" :aria-invalid="invalid" autocomplete="off" required />
      </FormField>
      <FormField v-slot="{ id, invalid }" label="Tasa anual bruta (%)" :error="wrong('annual_rate')">
        <input :id="id" v-model="form.rate" inputmode="decimal" :aria-invalid="invalid" autocomplete="off" required />
      </FormField>
      <FormField v-slot="{ id, invalid }" label="Fecha de inicio" :error="wrong('start_date')">
        <input :id="id" v-model="form.start_date" type="date" :max="today()" :aria-invalid="invalid" required />
      </FormField>
      <FormField v-if="!old" v-slot="{ id, invalid }" label="Fecha de vencimiento" :error="wrong('maturity_date')">
        <input :id="id" v-model="form.maturity_date" type="date" :aria-invalid="invalid" required />
      </FormField>
    </div>

    <template v-if="!old">
      <label class="check">
        <input v-model="form.started" type="checkbox" /> No tengo su historia completa: registrar desde una fecha de corte
      </label>
      <FormField
        v-if="form.started" v-slot="{ id, invalid }" label="Fecha de corte" :error="wrong('opening_date')"
        hint="Escribe arriba el capital que tenía ese día. No se descuenta de tu efectivo"
      >
        <input :id="id" v-model="form.opening_date" type="date" :max="today()" :aria-invalid="invalid" required />
      </FormField>
    </template>

    <details>
      <summary>Cómo se calculan los estimados</summary>
      <p>Revisa en tu contrato cuántos días usa BIM. Solo afecta los estimados, no lo que registres.</p>
      <div class="grid">
        <FormField v-slot="{ id }" label="Días por año para el interés">
          <select :id="id" v-model="form.interest_basis"><option :value="360">360</option><option :value="365">365</option></select>
        </FormField>
        <FormField v-slot="{ id }" label="Días por año para la retención">
          <select :id="id" v-model="form.withholding_basis"><option :value="360">360</option><option :value="365">365</option></select>
        </FormField>
      </div>
    </details>

    <details v-if="dates.length && (old || form.product === 'CEDE')" :open="Boolean(old || wrong('payment_dates'))">
      <summary>Ajustar fechas de pago</summary>
      <DateList
        v-model="dates" :error="wrong('payment_dates')" :maturity-locked="!old" :can-add="form.product === 'CEDE'"
      />
    </details>
    <p v-else-if="wrong('payment_dates')" class="bad">{{ wrong('payment_dates') }}</p>

    <template v-if="!old && calculated">
      <p v-if="stale" class="notice warn">Cambiaste las condiciones. Vuelve a calcular los pagos; se conserva lo que ya marcaste.</p>
      <template v-else>
        <p v-if="missing.length" class="notice warn">
          Sin tasa de retención para {{ missing.join(', ') }}: captura la retención de tu documento.
        </p>
        <PaymentTable v-model="rows" currency="MXN" :errors="error?.fields ?? {}" />
        <FormField v-slot="{ id }" label="Nota (opcional)" :error="wrong('note')">
          <input :id="id" v-model="form.note" maxlength="500" autocomplete="off" />
        </FormField>
        <EvidenceUpload v-model="evidence" :max="10" :error="wrong('evidence_ids')" />
      </template>
    </template>
    <div class="actions">
      <button :disabled="busy">{{ calculated && !stale ? 'Ver efecto' : 'Calcular pagos' }}</button>
      <button type="button" class="quiet" :disabled="busy" @click="emit('cancel')">Cancelar</button>
    </div>
  </form>
</template>
