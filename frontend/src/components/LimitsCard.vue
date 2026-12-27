<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { api, asApiError, type Account, type ApiError, type TradingSettings } from '../api/client'
import type { ListedInstrument } from '../catalog'
import { toFraction, toPercent } from '../contracts'
import { day, decimal, money, today, toPlain } from '../format'
import { MARKET_NAMES } from '../ledger'
import { asksCode } from '../orders'
import CodeField from './CodeField.vue'
import ErrorNotice from './ErrorNotice.vue'
import FormField from './FormField.vue'

const props = defineProps<{
  settings: TradingSettings; accounts: Account[]; listings: ListedInstrument[]; alias: (id: string) => string
}>()
const emit = defineEmits<{ saved: [TradingSettings] }>()

type Section = 'limits' | 'fees' | 'tax'
const limits = reactive({ order: '', month: '', age: '1', listings: [] as string[] })
const fees = reactive({ account_id: '', commission: '', vat: '' })
const tax = reactive({ listing_id: '', rate: '', valid_from: today(), source: '' })
const code = ref('')
const needsCode = ref(false)
const failed = ref<{ section: Section; error: ApiError } | null>(null)
const saved = ref<Section | null>(null)
const busy = ref(false)

const problem = (section: Section) => (failed.value?.section === section ? failed.value.error : null)
const ticker = (id: string) => {
  const found = props.listings.find((l) => l.id === id)
  return found ? `${found.ticker} · ${MARKET_NAMES[found.market]}` : ''
}
watch(() => props.settings.limits, (current) => {
  if (current) Object.assign(limits, {
    order: current.max_order_mxn, month: current.max_month_mxn, age: String(current.max_price_age_days),
    listings: [...current.listing_ids],
  })
}, { immediate: true })
watch(() => fees.account_id, (id) => {
  const current = props.settings.fees.find((f) => f.account_id === id)
  fees.commission = current ? toPercent(current.commission_rate) : ''
  fees.vat = current ? toPercent(current.vat_rate) : ''
})
const usage = computed(() => props.settings.usage.map((u) => ({ ...u, name: u.mode === 'real' ? 'Real' : 'Práctica' })))

async function save(section: Section, path: string, body: Record<string, unknown>) {
  busy.value = true
  failed.value = saved.value = null
  try {
    emit('saved', await api<TradingSettings>('POST', path, body))
    saved.value = section
    if (section === 'limits') needsCode.value = false
  } catch (e) {
    const error = asApiError(e)
    failed.value = { section, error }
    if (section === 'limits' && asksCode(error)) needsCode.value = true
  } finally {
    busy.value = false
    code.value = ''
  }
}
const saveLimits = () => save('limits', '/trading-limits', {
  max_order_mxn: toPlain(limits.order), max_month_mxn: toPlain(limits.month), max_price_age_days: Number(limits.age),
  listing_ids: limits.listings, ...(needsCode.value ? { code: code.value } : {}),
})
const saveFees = () => save('fees', '/trading-fees', {
  account_id: fees.account_id, commission_rate: toFraction(fees.commission), vat_rate: toFraction(fees.vat),
})
const saveTax = () => save('tax', '/sale-tax-rates', { ...tax, rate: toFraction(tax.rate) })
</script>

<template>
  <section class="card" aria-labelledby="limits-title">
    <h2 id="limits-title">Límites</h2>
    <p>
      Ninguna orden real puede rebasarlos, la prepares tú o Claude. Ampliarlos pide tu código; reducirlos, no. El máximo
      mensual suma compras y ventas.
    </p>
    <div class="scroll">
      <table>
        <thead><tr><th>Este mes</th><th class="number">Usado</th><th class="number">Disponible</th></tr></thead>
        <tbody>
          <tr v-for="u in usage" :key="u.mode">
            <th scope="row">{{ u.name }}</th>
            <td class="number">{{ money(u.used_month_mxn, 'MXN') }}</td>
            <td class="number">{{ money(u.left_month_mxn, 'MXN') }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-if="!listings.length" class="notice warn">
      Primero agrega un ETF en <RouterLink to="/catalogo">Cuentas y ETF</RouterLink>.
    </p>
    <form v-else @submit.prevent="saveLimits">
      <h3>{{ settings.limits ? 'Cambiar límites' : 'Definir límites' }}</h3>
      <div class="grid">
        <FormField v-slot="{ id, invalid }" label="Máximo por orden (MXN)" :error="problem('limits')?.fields.max_order_mxn">
          <input :id="id" v-model="limits.order" inputmode="decimal" autocomplete="off" required :aria-invalid="invalid" />
        </FormField>
        <FormField v-slot="{ id, invalid }" label="Máximo por mes (MXN)" :error="problem('limits')?.fields.max_month_mxn">
          <input :id="id" v-model="limits.month" inputmode="decimal" autocomplete="off" required :aria-invalid="invalid" />
        </FormField>
        <FormField
          v-slot="{ id, invalid }" label="Antigüedad máxima del precio (días)" hint="De 0 a 7"
          :error="problem('limits')?.fields.max_price_age_days"
        >
          <input :id="id" v-model="limits.age" type="number" min="0" max="7" required :aria-invalid="invalid" />
        </FormField>
      </div>
      <fieldset class="checks">
        <legend>ETF permitidos</legend>
        <label v-for="l in listings" :key="l.id" class="check">
          <input v-model="limits.listings" type="checkbox" :value="l.id" /> {{ l.ticker }} · {{ MARKET_NAMES[l.market] }}
        </label>
      </fieldset>
      <p v-if="problem('limits')?.fields.listing_ids" class="bad">{{ problem('limits')?.fields.listing_ids }}</p>
      <CodeField v-if="needsCode" v-model="code" :error="problem('limits')?.fields.code" />
      <ErrorNotice :error="problem('limits')" />
      <p v-if="saved === 'limits'" role="status" class="notice good">Límites guardados.</p>
      <button :disabled="busy">Guardar límites</button>
    </form>
  </section>

  <section class="card" aria-labelledby="fees-title">
    <h2 id="fees-title">Comisiones por cuenta</h2>
    <p>Sirven para estimar el costo de una orden. Usa las de tu contrato.</p>
    <ul v-if="settings.fees.length" class="list">
      <li v-for="f in settings.fees" :key="f.account_id">
        {{ alias(f.account_id) }}: {{ decimal(toPercent(f.commission_rate)) }} % más {{ decimal(toPercent(f.vat_rate)) }} % de IVA
      </li>
    </ul>
    <form @submit.prevent="saveFees">
      <div class="grid">
        <FormField v-slot="{ id }" label="Cuenta de la comisión" :error="problem('fees')?.fields.account_id">
          <select :id="id" v-model="fees.account_id" required>
            <option value="" disabled>Elige una cuenta</option>
            <option v-for="a in accounts" :key="a.id" :value="a.id">{{ a.alias }}</option>
          </select>
        </FormField>
        <FormField v-slot="{ id, invalid }" label="Comisión (%)" hint="Por ejemplo, 0.25" :error="problem('fees')?.fields.commission_rate">
          <input :id="id" v-model="fees.commission" inputmode="decimal" autocomplete="off" required :aria-invalid="invalid" />
        </FormField>
        <FormField v-slot="{ id, invalid }" label="IVA de la comisión (%)" :error="problem('fees')?.fields.vat_rate">
          <input :id="id" v-model="fees.vat" inputmode="decimal" autocomplete="off" required :aria-invalid="invalid" />
        </FormField>
      </div>
      <ErrorNotice :error="problem('fees')" />
      <p v-if="saved === 'fees'" role="status" class="notice good">Comisión guardada.</p>
      <button :disabled="busy">Guardar comisión</button>
    </form>
  </section>

  <section class="card" aria-labelledby="tax-title">
    <h2 id="tax-title">Impuesto por venta</h2>
    <p>
      Depende del ETF y de tu situación, así que la aplicación no supone ninguna tasa. Sin ella, el impuesto de una venta
      aparece como faltante.
    </p>
    <ul v-if="settings.sale_tax_rates.length" class="list">
      <li v-for="r in settings.sale_tax_rates" :key="r.listing_id + r.valid_from">
        {{ ticker(r.listing_id) }}: {{ decimal(toPercent(r.rate)) }} % desde el {{ day(r.valid_from) }}
        <small class="muted block">{{ r.source }}</small>
      </li>
    </ul>
    <details>
      <summary>Agregar o corregir una tasa</summary>
      <form @submit.prevent="saveTax">
        <div class="grid">
          <FormField v-slot="{ id }" label="ETF de la tasa" :error="problem('tax')?.fields.listing_id">
            <select :id="id" v-model="tax.listing_id" required>
              <option value="" disabled>Elige un ETF</option>
              <option v-for="l in listings" :key="l.id" :value="l.id">{{ ticker(l.id) }}</option>
            </select>
          </FormField>
          <FormField v-slot="{ id, invalid }" label="Tasa sobre la ganancia (%)" :error="problem('tax')?.fields.rate">
            <input :id="id" v-model="tax.rate" inputmode="decimal" autocomplete="off" required :aria-invalid="invalid" />
          </FormField>
          <FormField v-slot="{ id, invalid }" label="Vigente desde" :error="problem('tax')?.fields.valid_from">
            <input :id="id" v-model="tax.valid_from" type="date" required :aria-invalid="invalid" />
          </FormField>
          <FormField v-slot="{ id, invalid }" label="Fuente" :error="problem('tax')?.fields.source">
            <input :id="id" v-model="tax.source" maxlength="200" required :aria-invalid="invalid" />
          </FormField>
        </div>
        <ErrorNotice :error="problem('tax')" />
        <p v-if="saved === 'tax'" role="status" class="notice good">Tasa guardada.</p>
        <button :disabled="busy">Guardar tasa de venta</button>
      </form>
    </details>
  </section>
</template>
