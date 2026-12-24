<script setup lang="ts">
import { computed } from 'vue'
import { difference, type PaymentRow } from '../contracts'
import { day, money, today } from '../format'

const props = defineProps<{ currency: string; errors: Record<string, string> }>()
const rows = defineModel<PaymentRow[]>({ required: true })

// Lo que todavía no llega no se puede registrar
const past = computed(() => rows.value.filter((row) => row.scheduled_date <= today()))
const future = computed(() => rows.value.length - past.value.length)
/** La API numera solo los pagos enviados. */
const position = (row: PaymentRow) => rows.value.filter((r) => r.paid).indexOf(row)
const wrong = (row: PaymentRow, field: string) => (row.paid ? props.errors[`payments.${position(row)}.${field}`] : undefined)
const off = (typed: string, estimated: string | null | undefined) => {
  const value = difference(typed, estimated)
  return value && value !== '0.00' ? value : null
}
const COLUMNS = [
  { field: 'interest', label: 'Interés bruto', estimate: 'gross' },
  { field: 'withholding', label: 'Retención', estimate: 'withholding' },
] as const
</script>

<template>
  <h3>Pagos recibidos</h3>
  <p>
    Los importes son estimados. Marca cada pago que ya recibiste y ajústalo a lo que dice tu documento:
    <strong>solo se registra lo marcado</strong>.
  </p>
  <div v-if="past.length" class="scroll">
    <table>
      <thead>
        <tr><th>Fecha programada</th><th>Pagado</th><th>Fecha real</th><th>Interés bruto</th><th>Retención</th><th>Capital</th></tr>
      </thead>
      <tbody>
        <tr v-for="row in past" :key="row.scheduled_date">
          <th scope="row" class="nowrap">
            {{ day(row.scheduled_date) }}<small v-if="row.is_maturity" class="muted block">Vencimiento</small>
          </th>
          <td><input v-model="row.paid" type="checkbox" :aria-label="`Pagado el ${day(row.scheduled_date)}`" /></td>
          <td>
            <input
              v-model="row.paid_on" type="date" :max="today()" :disabled="!row.paid"
              :aria-label="`Fecha real del ${day(row.scheduled_date)}`" :aria-invalid="Boolean(wrong(row, 'trade_date'))"
            />
            <small v-if="wrong(row, 'trade_date')" class="bad block">{{ wrong(row, 'trade_date') }}</small>
          </td>
          <td v-for="c in COLUMNS" :key="c.field">
            <input
              v-model="row[c.field]" inputmode="decimal" autocomplete="off" class="price" :disabled="!row.paid"
              :aria-label="`${c.label} del ${day(row.scheduled_date)}`" :aria-invalid="Boolean(wrong(row, c.field))"
            />
            <small v-if="wrong(row, c.field)" class="bad block">{{ wrong(row, c.field) }}</small>
            <small v-else-if="row.paid && off(row[c.field], row.estimate?.[c.estimate])" class="warn block">
              Diferencia: {{ money(off(row[c.field], row.estimate?.[c.estimate]), currency) }}
            </small>
            <small v-else-if="row.estimate && row.estimate[c.estimate] === null" class="muted block">
              Sin tasa para estimarla
            </small>
          </td>
          <td>
            <input
              v-if="row.is_maturity" v-model="row.principal" inputmode="decimal" autocomplete="off" class="price"
              :disabled="!row.paid" :aria-label="`Capital del ${day(row.scheduled_date)}`"
              :aria-invalid="Boolean(wrong(row, 'principal'))"
            />
            <small v-if="wrong(row, 'principal')" class="bad block">{{ wrong(row, 'principal') }}</small>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
  <p v-if="future" class="muted">
    {{ future === 1 ? 'Falta 1 pago por llegar.' : `Faltan ${future} pagos por llegar.` }} Podrás registrarlos en su fecha.
  </p>
</template>
