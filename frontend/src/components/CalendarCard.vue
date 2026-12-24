<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { api, asApiError, query, type ApiError, type PaymentCalendar } from '../api/client'
import { PAYMENT_STATUS } from '../contracts'
import { day, money, plusDays, today } from '../format'
import ErrorNotice from './ErrorNotice.vue'
import FormField from './FormField.vue'

defineProps<{ alias: (id: string) => string }>()
const period = reactive({ from: today(), to: plusDays(today(), 90) })
const data = ref<PaymentCalendar | null>(null)
const error = ref<ApiError | null>(null)
let latest = 0

// Lo vencido va primero, aunque quede fuera del periodo
const rows = computed(() => (data.value ? [...data.value.overdue, ...data.value.items] : []))
const pending = computed(() => rows.value.some((i) => i.status === 'overdue' || i.status === 'expected'))

watch(period, async () => {
  if (!period.from || !period.to) return
  const request = ++latest
  try {
    const result = await api<PaymentCalendar>('GET', `/payment-calendar${query(period)}`)
    if (request === latest) { data.value = result; error.value = null }
  } catch (e) { if (request === latest) { data.value = null; error.value = asApiError(e) } }
}, { immediate: true })
</script>

<template>
  <section class="card" aria-labelledby="calendar-title">
    <h2 id="calendar-title">Calendario de pagos</h2>
    <div class="grid">
      <FormField v-slot="{ id }" label="Desde"><input :id="id" v-model="period.from" type="date" /></FormField>
      <FormField v-slot="{ id, invalid }" label="Hasta" :error="error?.fields.to">
        <input :id="id" v-model="period.to" type="date" :aria-invalid="invalid" />
      </FormField>
    </div>
    <ErrorNotice v-if="!error?.fields.to" :error="error" />
    <template v-if="data">
      <p v-if="data.overdue.length" class="notice warn">
        {{ data.overdue.length === 1 ? 'Hay 1 pago vencido' : `Hay ${data.overdue.length} pagos vencidos` }} sin registrar.
        Aparecen aquí sin importar el periodo.
      </p>
      <p v-if="data.missing.length" class="notice warn">
        Sin tasa de retención para {{ data.missing.join(', ') }}: agrégala abajo para estimar el neto.
      </p>
      <p v-if="!rows.length" class="muted">No hay pagos programados en este periodo.</p>
      <div v-else class="scroll">
        <table>
          <thead>
            <tr><th>Contrato</th><th>Fecha</th><th>Estado</th><th class="number">Capital</th><th class="number">Interés</th>
              <th class="number">Retención</th><th class="number">Neto</th></tr>
          </thead>
          <tbody>
            <tr v-for="i in rows" :key="i.contract_id + i.scheduled_date">
              <th scope="row">
                <RouterLink :to="{ path: '/contratos', query: { contrato: i.contract_id } }">{{ i.alias }}</RouterLink>
                <small class="muted block">{{ i.product }} · {{ alias(i.account_id) }}</small>
              </th>
              <td class="nowrap">{{ day(i.scheduled_date) }}<small v-if="i.is_maturity" class="muted block">Vencimiento</small></td>
              <td :class="{ warn: i.status === 'overdue' }">{{ PAYMENT_STATUS[i.status] }}</td>
              <td class="number">
                <template v-if="i.principal !== '0'">{{ money(i.principal, data.currency) }}</template>
                <template v-else-if="i.paid && i.paid.principal !== '0'">{{ money(i.paid.principal, data.currency) }}</template>
              </td>
              <template v-if="i.paid">
                <td class="number">{{ money(i.paid.gross, data.currency) }}</td>
                <td class="number">{{ money(i.paid.withholding, data.currency) }}</td>
                <td class="number">{{ money(i.paid.net, data.currency) }}</td>
              </template>
              <template v-else>
                <td v-for="(value, n) in [i.estimate?.gross, i.estimate?.withholding, i.estimate?.net]" :key="n" class="number muted">
                  {{ money(value ?? null, data.currency) }}<small v-if="value" class="block">Estimado</small>
                </td>
              </template>
            </tr>
          </tbody>
          <tfoot v-if="pending">
            <tr>
              <th scope="row">Por cobrar</th><td></td><td></td>
              <td class="number">{{ money(data.totals.principal, data.currency) }}</td>
              <td class="number">{{ money(data.totals.gross, data.currency) }}</td>
              <td class="number">{{ money(data.totals.withholding, data.currency) }}</td>
              <td class="number">{{ money(data.totals.net, data.currency) }}</td>
            </tr>
          </tfoot>
        </table>
      </div>
      <p v-if="pending" class="muted">Por cobrar suma lo vencido y lo que está por llegar. Los intereses son estimados.</p>
    </template>
  </section>
</template>
