<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { api, asApiError, type ApiError, type WithholdingRate } from '../api/client'
import { toFraction, toPercent } from '../contracts'
import { decimal } from '../format'
import ErrorNotice from './ErrorNotice.vue'
import FormField from './FormField.vue'

const emit = defineEmits<{ added: [] }>()
const rates = ref<WithholdingRate[]>([])
const form = reactive({ year: '', rate: '', source: '' })
const error = ref<ApiError | null>(null)
const message = ref('')
const busy = ref(false)

const load = async () => (rates.value = await api<WithholdingRate[]>('GET', '/withholding-rates'))
onMounted(() => load().catch((e) => (error.value = asApiError(e))))

async function save() {
  busy.value = true
  error.value = null
  message.value = ''
  try {
    const body = { year: Number(form.year), rate: toFraction(form.rate), source: form.source }
    await api('POST', '/withholding-rates', body)
    message.value = `Tasa de ${form.year} guardada.`
    Object.assign(form, { year: '', rate: '', source: '' })
    emit('added')
    await load()
  } catch (e) { error.value = asApiError(e) } finally { busy.value = false }
}
</script>

<template>
  <section class="card" aria-labelledby="rates-title">
    <h2 id="rates-title">Tasas de retención de ISR</h2>
    <p>Son anuales, se aplican al capital y solo sirven para estimar. No cambian lo que ya registraste.</p>
    <div class="scroll">
      <table>
        <thead><tr><th>Año</th><th class="number">Tasa</th><th>Fuente</th></tr></thead>
        <tbody>
          <tr v-for="r in rates" :key="r.year">
            <th scope="row">{{ r.year }}</th>
            <td class="number">{{ decimal(toPercent(r.rate)) }} %</td>
            <td class="note">
              <a v-if="r.shared && r.source.startsWith('https://')" :href="r.source" target="_blank" rel="noopener noreferrer">
                Ley de Ingresos de la Federación {{ r.year }}
              </a>
              <template v-else>{{ r.source }}</template>
              <small v-if="!r.shared" class="muted block">Agregada por ti</small>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <details>
      <summary>Agregar o corregir la tasa de un año</summary>
      <form @submit.prevent="save">
        <div class="grid">
          <FormField v-slot="{ id, invalid }" label="Año de la tasa" :error="error?.fields.year">
            <input :id="id" v-model="form.year" inputmode="numeric" pattern="[0-9]{4}" required :aria-invalid="invalid" />
          </FormField>
          <FormField v-slot="{ id, invalid, describedby }" label="Tasa anual de ISR (%)" :error="error?.fields.rate" hint="Por ejemplo, 0.90">
            <input
              :id="id" v-model="form.rate" inputmode="decimal" autocomplete="off" required :aria-invalid="invalid"
              :aria-describedby="describedby"
            />
          </FormField>
          <FormField v-slot="{ id, invalid }" label="Fuente de la tasa" :error="error?.fields.source">
            <input :id="id" v-model="form.source" maxlength="200" required :aria-invalid="invalid" />
          </FormField>
        </div>
        <button :disabled="busy">Guardar tasa</button>
      </form>
    </details>
    <p v-if="message" role="status" class="notice good">{{ message }}</p>
    <ErrorNotice :error="error" />
  </section>
</template>
