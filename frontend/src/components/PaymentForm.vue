<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { api, asApiError, type ApiError, type Contract, type Draft } from '../api/client'
import { difference, paymentInput } from '../contracts'
import { day, money, today } from '../format'
import DraftPreview from './DraftPreview.vue'
import ErrorNotice from './ErrorNotice.vue'
import EvidenceUpload from './EvidenceUpload.vue'
import FormField from './FormField.vue'

/** `date`: fecha programada que se va a registrar; vacía si el pago no estaba en el calendario. */
const props = defineProps<{ contract: Contract; date: string }>()
const emit = defineEmits<{ saved: []; cancel: [] }>()

const open = computed(() => props.contract.schedule.filter((i) => i.status !== 'before_opening' && i.status !== 'cancelled'))
const form = reactive({ scheduled_date: props.date, paid_on: today(), principal: '', interest: '', withholding: '' })
const evidence = ref<string[]>([])
const draft = ref<Draft | null>(null)
const error = ref<ApiError | null>(null)
const busy = ref(false)
const item = computed(() => props.contract.schedule.find((i) => i.scheduled_date === form.scheduled_date))

watch(item, (chosen) => {
  if (!chosen) return
  // En un vencimiento al que solo le falta el capital, el interés ya está registrado
  const pending = chosen.paid?.gross && chosen.paid.gross !== '0' ? null : chosen.estimate
  Object.assign(form, {
    paid_on: chosen.scheduled_date <= today() ? chosen.scheduled_date : today(),
    principal: chosen.principal === '0' ? '' : chosen.principal,
    interest: pending?.gross ?? '', withholding: pending?.withholding ?? '',
  })
}, { immediate: true })

const off = (typed: string, estimated: string | null | undefined) => {
  const value = item.value?.paid ? null : difference(typed, estimated)
  return value && value !== '0.00' ? `Diferencia contra lo estimado: ${money(value, props.contract.currency)}` : undefined
}
const wrong = (field: string) => error.value?.fields[field]

async function attempt(action: () => Promise<void>) {
  busy.value = true
  error.value = null
  try { await action() } catch (e) { error.value = asApiError(e) } finally { busy.value = false }
}
const preview = () => attempt(async () => {
  draft.value = await api<Draft>('POST', '/transaction-drafts', {
    account_id: props.contract.account_id, contract_id: props.contract.id, ...paymentInput(form),
    ...(evidence.value.length ? { evidence_ids: evidence.value } : {}),
  })
})
async function back() {
  const id = draft.value?.id
  draft.value = null
  if (id) await api('DELETE', `/transaction-drafts/${id}`).catch(() => {})
}
const confirm = (accept_duplicates: boolean) => attempt(async () => {
  await api('POST', `/transaction-drafts/${draft.value!.id}/confirm`, { accept_duplicates })
  emit('saved')
})
</script>

<template>
  <ErrorNotice :error="error" />
  <DraftPreview v-if="draft" :draft="draft" :busy="busy" @confirm="confirm" @back="back" />
  <form v-else class="card" @submit.prevent="preview">
    <p>Los importes son estimados. Cámbialos por los de tu documento.</p>
    <div class="grid">
      <FormField v-slot="{ id }" label="Pago programado" :error="wrong('scheduled_date')">
        <select :id="id" v-model="form.scheduled_date">
          <option value="">No estaba programado</option>
          <option v-for="i in open" :key="i.scheduled_date" :value="i.scheduled_date">
            {{ day(i.scheduled_date) }}{{ i.is_maturity ? ' · Vencimiento' : '' }}{{ i.status === 'paid' ? ' · Ya pagado' : '' }}
          </option>
        </select>
      </FormField>
      <FormField v-slot="{ id, invalid }" label="Fecha en que se pagó" :error="wrong('trade_date')">
        <input :id="id" v-model="form.paid_on" type="date" :max="today()" :aria-invalid="invalid" required />
      </FormField>
      <FormField
        v-slot="{ id, invalid }" label="Interés bruto" :error="wrong('interest')" :hint="off(form.interest, item?.estimate?.gross)"
      >
        <input :id="id" v-model="form.interest" inputmode="decimal" :aria-invalid="invalid" autocomplete="off" />
      </FormField>
      <FormField
        v-slot="{ id, invalid }" label="Retención" :error="wrong('withholding')"
        :hint="off(form.withholding, item?.estimate?.withholding)"
      >
        <input :id="id" v-model="form.withholding" inputmode="decimal" :aria-invalid="invalid" autocomplete="off" />
      </FormField>
      <FormField
        v-slot="{ id, invalid }" label="Capital devuelto" :error="wrong('principal')" hint="Vacío si solo pagó intereses"
      >
        <input :id="id" v-model="form.principal" inputmode="decimal" :aria-invalid="invalid" autocomplete="off" />
      </FormField>
    </div>
    <EvidenceUpload v-model="evidence" :max="10" :error="wrong('evidence_ids')" />
    <div class="actions">
      <button :disabled="busy">Ver efecto</button>
      <button type="button" class="quiet" :disabled="busy" @click="emit('cancel')">Cancelar</button>
    </div>
  </form>
</template>
