<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { api, asApiError, type ApiError, type TradingSettings } from '../api/client'
import { useCatalog } from '../catalog'
import CodeField from '../components/CodeField.vue'
import ErrorNotice from '../components/ErrorNotice.vue'
import FormField from '../components/FormField.vue'
import LimitsCard from '../components/LimitsCard.vue'
import { decimal, toPlain } from '../format'
import { MARKET_NAMES } from '../ledger'
import { sum } from '../orders'

type Control = 'PAUSE' | 'RESUME' | 'ENABLE_REAL' | 'PRACTICE_RESET'
const { accounts, listings, load, alias } = useCatalog()
const settings = ref<TradingSettings | null>(null)
const error = ref<ApiError | null>(null)
const ruleError = ref<ApiError | null>(null)
const ruleSaved = ref(false)
const busy = ref(false)
const code = ref('')
/** Lo que espera un código. */
const asking = ref<'RESUME' | 'ENABLE_REAL' | null>(null)
const resetting = ref(false)

const emptyRules = () => ({
  currency: 'MXN', tolerance: '5', allow_sells: false, contribution_amount: '', contribution_days: '',
  targets: [{ listing_id: '', weight: '' }],
})
const account = ref('')
const rules = reactive(emptyRules())
const total = computed(() => sum(rules.targets.map((t) => t.weight)))
const candidates = computed(() => listings.value.filter((l) => l.currency === rules.currency))
watch([account, () => settings.value?.rules], () => {
  const current = settings.value?.rules.find((r) => r.account_id === account.value)
  Object.assign(rules, current ? {
    currency: current.currency, tolerance: current.tolerance, allow_sells: current.allow_sells,
    contribution_amount: current.contribution_amount ?? '', contribution_days: current.contribution_days.join(', '),
    targets: current.targets.map((t) => ({ ...t })),
  } : emptyRules())
})

onMounted(async () => {
  try {
    const [, found] = await Promise.all([load(), api<TradingSettings>('GET', '/trading-settings')])
    settings.value = found
    if (accounts.value.length === 1) account.value = accounts.value[0]!.id
  } catch (e) { error.value = asApiError(e) }
})

async function control(kind: Control) {
  busy.value = true
  error.value = null
  try {
    const body = asking.value === kind ? { kind, code: code.value } : { kind }
    settings.value = await api<TradingSettings>('POST', '/trading-control', body)
    asking.value = null
    resetting.value = false
  } catch (e) { error.value = asApiError(e) } finally {
    busy.value = false
    code.value = ''
  }
}

async function saveRules() {
  busy.value = true
  ruleError.value = null
  ruleSaved.value = false
  try {
    settings.value = await api<TradingSettings>('POST', '/investment-rules', {
      account_id: account.value, currency: rules.currency, tolerance: toPlain(rules.tolerance),
      allow_sells: rules.allow_sells, contribution_amount: toPlain(rules.contribution_amount) || null,
      contribution_days: rules.contribution_days.split(',').map((d) => d.trim()).filter(Boolean).map(Number),
      targets: rules.targets.map((t) => ({ listing_id: t.listing_id, weight: toPlain(t.weight) })),
    })
    ruleSaved.value = true
  } catch (e) { ruleError.value = asApiError(e) } finally { busy.value = false }
}
const daysError = computed(() =>
  Object.entries(ruleError.value?.fields ?? {}).find(([field]) => field.startsWith('contribution_days'))?.[1])
</script>

<template>
  <h1>Reglas y límites</h1>
  <ErrorNotice :error="error" />
  <template v-if="settings">
    <section class="card" aria-labelledby="state-title">
      <h2 id="state-title">Estado de las órdenes</h2>
      <p v-if="settings.paused" class="notice bad">
        <strong>Paro activo.</strong> No se puede preparar, aprobar ni capturar ninguna orden. Lo que ya capturaste sigue
        vigente en tu institución: cancélalo ahí si hace falta.
      </p>
      <p v-else>El paro detiene todas las órdenes al instante e invalida las que aprobaste y no has capturado.</p>
      <button v-if="!settings.paused" type="button" :disabled="busy" @click="control('PAUSE')">Activar el paro</button>
      <button v-else-if="asking !== 'RESUME'" type="button" @click="asking = 'RESUME'">Quitar el paro</button>

      <h3>Órdenes reales</h3>
      <p v-if="settings.real_enabled" class="good">Habilitadas. Cada una necesita tu aprobación.</p>
      <template v-else>
        <p>Antes de habilitarlas, completa estos pasos:</p>
        <ul class="list">
          <li>{{ settings.limits ? '✓' : '○' }} Definir tus límites</li>
          <li>{{ settings.practice.buy_done ? '✓' : '○' }} Una compra de práctica completa</li>
          <li>{{ settings.practice.sell_done ? '✓' : '○' }} Una venta de práctica completa</li>
        </ul>
        <button
          v-if="asking !== 'ENABLE_REAL'" type="button" @click="asking = 'ENABLE_REAL'"
          :disabled="!settings.limits || !settings.practice.buy_done || !settings.practice.sell_done"
        >Habilitar órdenes reales</button>
      </template>

      <form v-if="asking" class="card" @submit.prevent="control(asking)">
        <CodeField v-model="code" :error="error?.fields.code" />
        <div class="actions">
          <button :disabled="busy">{{ asking === 'RESUME' ? 'Confirmar y quitar el paro' : 'Confirmar y habilitar' }}</button>
          <button type="button" class="quiet" @click="asking = null">Cancelar</button>
        </div>
      </form>

      <h3>Práctica</h3>
      <p>Usa tus posiciones más 100,000 MXN y 5,000 USD ficticios. No cambia tus cifras ni tu historial.</p>
      <button v-if="!resetting" type="button" class="quiet" @click="resetting = true">Reiniciar la práctica</button>
      <div v-else class="actions">
        <span>Se cancelan las órdenes de práctica abiertas y se empieza de nuevo.</span>
        <button type="button" :disabled="busy" @click="control('PRACTICE_RESET')">Sí, reiniciar</button>
        <button type="button" class="quiet" @click="resetting = false">Cancelar</button>
      </div>
    </section>

    <LimitsCard :settings="settings" :accounts="accounts" :listings="listings" :alias="alias" @saved="settings = $event" />

    <section class="card" aria-labelledby="rules-title">
      <h2 id="rules-title">Distribución objetivo y aportación</h2>
      <p>
        Tú eliges los ETF y sus porcentajes; la aplicación no los recomienda. Por ahora solo se guardan: todavía no se
        calculan propuestas a partir de estas reglas.
      </p>
      <form @submit.prevent="saveRules">
        <div class="grid">
          <FormField v-slot="{ id }" label="Cuenta de las reglas" :error="ruleError?.fields.account_id">
            <select :id="id" v-model="account" required>
              <option value="" disabled>Elige una cuenta</option>
              <option v-for="a in accounts" :key="a.id" :value="a.id">{{ a.alias }}</option>
            </select>
          </FormField>
          <FormField v-slot="{ id }" label="Moneda de las reglas" :error="ruleError?.fields.currency">
            <select :id="id" v-model="rules.currency"><option>MXN</option><option>USD</option></select>
          </FormField>
          <FormField
            v-slot="{ id, invalid }" label="Tolerancia (puntos)" hint="Cuánto puede desviarse un ETF antes de rebalancear"
            :error="ruleError?.fields.tolerance"
          >
            <input :id="id" v-model="rules.tolerance" inputmode="decimal" required :aria-invalid="invalid" />
          </FormField>
          <FormField
            v-slot="{ id, invalid }" label="Aportación (opcional)" :error="ruleError?.fields.contribution_amount"
          >
            <input :id="id" v-model="rules.contribution_amount" inputmode="decimal" autocomplete="off" :aria-invalid="invalid" />
          </FormField>
          <FormField v-slot="{ id, invalid }" label="Días del mes" hint="Hasta 4, del 1 al 28. Por ejemplo, 1, 15" :error="daysError">
            <input :id="id" v-model="rules.contribution_days" autocomplete="off" :aria-invalid="invalid" />
          </FormField>
        </div>
        <label class="check"><input v-model="rules.allow_sells" type="checkbox" /> Permitir ventas para rebalancear</label>
        <div v-for="(t, i) in rules.targets" :key="i" class="grid">
          <FormField v-slot="{ id, invalid }" :label="`ETF ${i + 1}`" :error="ruleError?.fields[`targets.${i}.listing_id`]">
            <select :id="id" v-model="t.listing_id" required :aria-invalid="invalid">
              <option value="" disabled>Elige un ETF</option>
              <option v-for="l in candidates" :key="l.id" :value="l.id">{{ l.ticker }} · {{ MARKET_NAMES[l.market] }}</option>
            </select>
          </FormField>
          <FormField v-slot="{ id, invalid }" :label="`Porcentaje ${i + 1}`" :error="ruleError?.fields[`targets.${i}.weight`]">
            <input :id="id" v-model="t.weight" inputmode="decimal" autocomplete="off" required :aria-invalid="invalid" />
          </FormField>
          <div v-if="rules.targets.length > 1" class="actions">
            <button type="button" class="quiet" :aria-label="`Quitar ETF ${i + 1}`" @click="rules.targets.splice(i, 1)">Quitar</button>
          </div>
        </div>
        <p :class="total === '100' ? 'good' : 'warn'">
          Suma: {{ total === null ? '—' : `${decimal(total)} %` }}<template v-if="total !== '100'">. Debe ser 100 %</template>
        </p>
        <p v-if="ruleError?.fields.targets" class="bad">{{ ruleError.fields.targets }}</p>
        <ErrorNotice :error="ruleError" />
        <p v-if="ruleSaved" role="status" class="notice good">Reglas guardadas.</p>
        <div class="actions">
          <button :disabled="busy">Guardar reglas</button>
          <button type="button" class="quiet" @click="rules.targets.push({ listing_id: '', weight: '' })">Agregar otro ETF</button>
        </div>
      </form>
    </section>
  </template>
</template>
