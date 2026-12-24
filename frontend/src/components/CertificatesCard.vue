<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { api, asApiError, type Account, type ApiError, type TaxCertificate } from '../api/client'
import { money, today, toPlain } from '../format'
import ErrorNotice from './ErrorNotice.vue'
import EvidenceUpload from './EvidenceUpload.vue'
import FormField from './FormField.vue'

const props = defineProps<{ accounts: Account[]; alias: (id: string) => string }>()
const certificates = ref<TaxCertificate[]>([])
const error = ref<ApiError | null>(null)
const message = ref('')
const busy = ref(false)
const evidence = ref<string[]>([])
const form = reactive({
  account_id: props.accounts.length === 1 ? props.accounts[0]!.id : '', year: String(Number(today().slice(0, 4)) - 1),
  nominal_interest: '', withholding: '',
})

const load = async () => (certificates.value = await api<TaxCertificate[]>('GET', '/tax-certificates'))
onMounted(() => load().catch((e) => (error.value = asApiError(e))))

async function save() {
  busy.value = true
  error.value = null
  message.value = ''
  try {
    await api('POST', '/tax-certificates', {
      account_id: form.account_id, year: Number(form.year), currency: 'MXN',
      nominal_interest: toPlain(form.nominal_interest), withholding: toPlain(form.withholding),
      ...(evidence.value.length ? { evidence_id: evidence.value[0] } : {}),
    })
    Object.assign(form, { nominal_interest: '', withholding: '' })
    evidence.value = []
    message.value = 'Constancia guardada.'
    await load()
  } catch (e) { error.value = asApiError(e) } finally { busy.value = false }
}
</script>

<template>
  <section class="card" aria-labelledby="certificates-title">
    <h2 id="certificates-title">Constancias fiscales</h2>
    <p>Compara los importes de tu constancia anual con lo que registraste. No modifica tus movimientos.</p>
    <div v-if="certificates.length" class="scroll">
      <table>
        <thead>
          <tr><th>Año y cuenta</th><th>Dato</th><th class="number">Constancia</th><th class="number">Tu registro</th>
            <th class="number">Diferencia</th></tr>
        </thead>
        <tbody v-for="c in certificates" :key="c.id">
          <tr
            v-for="[name, reported, recorded, difference] in [
              ['Interés nominal', c.nominal_interest, c.recorded_interest, c.interest_difference],
              ['ISR retenido', c.withholding, c.recorded_withholding, c.withholding_difference],
            ] as const" :key="name" :class="{ 'wrong-row': difference !== '0' }"
          >
            <th scope="row">
              {{ c.year }} · {{ alias(c.account_id) }}
              <template v-if="name === 'Interés nominal'">
                <small v-if="!c.history_complete" class="muted block">
                  Algún contrato se registró desde una fecha de corte: pueden faltar pagos.
                </small>
                <small v-if="c.evidence_id" class="block">
                  <a :href="`/api/v1/evidence/${c.evidence_id}`" download>Ver constancia</a>
                </small>
              </template>
            </th>
            <td>{{ name }}</td>
            <td class="number">{{ money(reported, c.currency) }}</td>
            <td class="number">{{ money(recorded, c.currency) }}</td>
            <td class="number">{{ money(difference, c.currency) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-if="message" role="status" class="notice good">{{ message }}</p>
    <ErrorNotice :error="error" />
    <form v-if="accounts.length" @submit.prevent="save">
      <h3>Capturar una constancia</h3>
      <div class="grid">
        <FormField v-slot="{ id, invalid }" label="Cuenta de la constancia" :error="error?.fields.account_id">
          <select :id="id" v-model="form.account_id" required :aria-invalid="invalid">
            <option value="" disabled>Elige una cuenta</option>
            <option v-for="a in accounts" :key="a.id" :value="a.id">{{ a.alias }}</option>
          </select>
        </FormField>
        <FormField v-slot="{ id, invalid }" label="Año de la constancia" :error="error?.fields.year">
          <input :id="id" v-model="form.year" inputmode="numeric" pattern="[0-9]{4}" required :aria-invalid="invalid" />
        </FormField>
        <FormField v-slot="{ id, invalid }" label="Interés nominal (MXN)" :error="error?.fields.nominal_interest">
          <input :id="id" v-model="form.nominal_interest" inputmode="decimal" autocomplete="off" required :aria-invalid="invalid" />
        </FormField>
        <FormField v-slot="{ id, invalid }" label="ISR retenido (MXN)" :error="error?.fields.withholding">
          <input :id="id" v-model="form.withholding" inputmode="decimal" autocomplete="off" required :aria-invalid="invalid" />
        </FormField>
      </div>
      <EvidenceUpload v-model="evidence" :max="1" :error="error?.fields.evidence_id" />
      <p class="muted">Si te equivocas, captúrala otra vez: vale la más reciente de cada cuenta y año.</p>
      <div class="actions"><button :disabled="busy">Comparar constancia</button></div>
    </form>
  </section>
</template>
