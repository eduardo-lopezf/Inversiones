<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import { api, asApiError, query, type ApiError, type Income } from '../api/client'
import { money, today } from '../format'
import { MARKET_NAMES } from '../ledger'
import ErrorNotice from './ErrorNotice.vue'
import FormField from './FormField.vue'

const period = reactive({ from: `${today().slice(0, 4)}-01-01`, to: today() })
const data = ref<Income | null>(null)
const error = ref<ApiError | null>(null)
let latest = 0

watch(period, async () => {
  if (!period.from || !period.to) return
  const request = ++latest
  try {
    const result = await api<Income>('GET', `/income${query(period)}`)
    if (request === latest) { data.value = result; error.value = null }
  } catch (e) { if (request === latest) { data.value = null; error.value = asApiError(e) } }
}, { immediate: true })
</script>

<template>
  <section class="card" aria-labelledby="income-title">
    <h2 id="income-title">Dividendos de todas las cuentas</h2>
    <div class="grid">
      <FormField v-slot="{ id }" label="Desde"><input :id="id" v-model="period.from" type="date" /></FormField>
      <FormField v-slot="{ id }" label="Hasta" :error="error?.fields.to">
        <input :id="id" v-model="period.to" type="date" />
      </FormField>
    </div>
    <ErrorNotice v-if="!error?.fields.to" :error="error" />
    <p v-if="data && !data.items.length" class="muted">No hay dividendos en este periodo.</p>
    <div v-else-if="data" class="scroll">
      <table>
        <thead>
          <tr><th>ETF</th><th class="number">Bruto</th><th class="number">Retención</th><th class="number">Neto</th></tr>
        </thead>
        <tbody>
          <tr v-for="i in data.items" :key="i.listing_id + i.currency">
            <th scope="row">{{ i.ticker }} <span class="muted">{{ MARKET_NAMES[i.market] }}</span></th>
            <td class="number">{{ money(i.gross, i.currency) }}</td>
            <td class="number">{{ money(i.withholding, i.currency) }}</td>
            <td class="number">{{ money(i.net, i.currency) }}</td>
          </tr>
        </tbody>
        <tfoot>
          <tr v-for="t in data.totals" :key="t.currency">
            <th scope="row">Total {{ t.currency }}</th>
            <td class="number">{{ money(t.gross, t.currency) }}</td>
            <td class="number">{{ money(t.withholding, t.currency) }}</td>
            <td class="number">{{ money(t.net, t.currency) }}</td>
          </tr>
        </tfoot>
      </table>
    </div>
  </section>
</template>
