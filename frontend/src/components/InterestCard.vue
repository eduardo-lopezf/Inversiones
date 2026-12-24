<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import { api, asApiError, query, type ApiError, type Interest } from '../api/client'
import { money, today } from '../format'
import ErrorNotice from './ErrorNotice.vue'
import FormField from './FormField.vue'

const period = reactive({ from: `${today().slice(0, 4)}-01-01`, to: today() })
const data = ref<Interest | null>(null)
const error = ref<ApiError | null>(null)
let latest = 0

watch(period, async () => {
  if (!period.from || !period.to) return
  const request = ++latest
  try {
    const result = await api<Interest>('GET', `/interest${query(period)}`)
    if (request === latest) { data.value = result; error.value = null }
  } catch (e) { if (request === latest) { data.value = null; error.value = asApiError(e) } }
}, { immediate: true })
</script>

<template>
  <section class="card" aria-labelledby="interest-title">
    <h2 id="interest-title">Intereses cobrados</h2>
    <div class="grid">
      <FormField v-slot="{ id }" label="Desde"><input :id="id" v-model="period.from" type="date" /></FormField>
      <FormField v-slot="{ id, invalid }" label="Hasta" :error="error?.fields.to">
        <input :id="id" v-model="period.to" type="date" :aria-invalid="invalid" />
      </FormField>
    </div>
    <ErrorNotice v-if="!error?.fields.to" :error="error" />
    <p v-if="data && !data.items.length" class="muted">No registraste intereses en este periodo.</p>
    <template v-else-if="data">
      <div class="scroll">
        <table>
          <thead>
            <tr><th>Año y contrato</th><th class="number">Bruto</th><th class="number">Retención de ISR</th>
              <th class="number">Neto</th></tr>
          </thead>
          <tbody v-for="y in data.years" :key="y.year">
            <tr v-for="i in data.items.filter((x) => x.year === y.year)" :key="i.contract_id">
              <th scope="row">{{ i.alias }} <span class="muted">{{ y.year }}</span></th>
              <td class="number">{{ money(i.gross, data.currency) }}</td>
              <td class="number">{{ money(i.withholding, data.currency) }}</td>
              <td class="number">{{ money(i.net, data.currency) }}</td>
            </tr>
            <tr>
              <th scope="row">Total {{ y.year }}</th>
              <td class="number"><strong>{{ money(y.gross, data.currency) }}</strong></td>
              <td class="number"><strong>{{ money(y.withholding, data.currency) }}</strong></td>
              <td class="number"><strong>{{ money(y.net, data.currency) }}</strong></td>
            </tr>
          </tbody>
          <tfoot v-if="data.years.length > 1">
            <tr>
              <th scope="row">Total del periodo</th>
              <td class="number">{{ money(data.total.gross, data.currency) }}</td>
              <td class="number">{{ money(data.total.withholding, data.currency) }}</td>
              <td class="number">{{ money(data.total.net, data.currency) }}</td>
            </tr>
          </tfoot>
        </table>
      </div>
      <p class="muted">Cada pago cuenta en el año en que lo recibiste.</p>
      <p><a :href="`/api/v1/interest/export${query(period)}`" download>Exportar estos pagos a CSV</a></p>
    </template>
  </section>
</template>
