<script setup lang="ts">
import { onMounted, reactive, ref, watch } from 'vue'
import { api, asApiError, type ApiError, type Instrument } from '../api/client'
import { INSTITUTION_NAMES, useCatalog } from '../catalog'
import ErrorNotice from '../components/ErrorNotice.vue'
import FormField from '../components/FormField.vue'
import PriceTable from '../components/PriceTable.vue'
import { MARKET_NAMES } from '../ledger'

const { accounts, instruments, listings, load, loaded } = useCatalog()
const loadError = ref<ApiError | null>(null)
const accountError = ref<ApiError | null>(null)
const etfError = ref<ApiError | null>(null)
const busy = ref(false)
const account = reactive({ institution_code: 'BANAMEX', alias: '', last4: '' })
const etf = reactive({ existing: '', name: '', isin: '', market: 'SIC', ticker: '', currency: 'MXN' })

watch(() => etf.market, (market) => (etf.currency = market === 'US' ? 'USD' : 'MXN'))

async function refresh() {
  try { await load(); loadError.value = null } catch (e) { loadError.value = asApiError(e) }
}
onMounted(refresh)

async function addAccount() {
  busy.value = true
  accountError.value = null
  try {
    await api('POST', '/accounts', { ...account, last4: account.last4 || null })
    Object.assign(account, { alias: '', last4: '' })
    await refresh()
  } catch (e) { accountError.value = asApiError(e) } finally { busy.value = false }
}

async function addEtf() {
  busy.value = true
  etfError.value = null
  try {
    if (!etf.existing) {
      const created = await api<Instrument>('POST', '/instruments', {
        name: etf.name, isin: etf.isin.trim().toUpperCase() || null,
      })
      // Si el listado falla, el siguiente intento usa el ETF ya creado
      etf.existing = created.id
      await refresh()
    }
    await api('POST', `/instruments/${etf.existing}/listings`, {
      market: etf.market, ticker: etf.ticker, currency: etf.currency,
    })
    Object.assign(etf, { existing: '', name: '', isin: '', ticker: '' })
    await refresh()
  } catch (e) { etfError.value = asApiError(e) } finally { busy.value = false }
}
</script>

<template>
  <h1>Cuentas y ETF</h1>
  <ErrorNotice :error="loadError" />
  <PriceTable v-if="listings.length" :listings="listings" />
  <div class="columns">
    <section class="card" aria-labelledby="accounts-title">
      <h2 id="accounts-title">Cuentas</h2>
      <ul v-if="accounts.length" class="list">
        <li v-for="a in accounts" :key="a.id">
          <strong>{{ a.alias }}</strong> <span class="muted">{{ INSTITUTION_NAMES[a.institution_code] ?? a.institution_code }} {{ a.masked_number }}</span>
        </li>
      </ul>
      <p v-else-if="loaded" class="muted">Agrega tu primera cuenta para empezar a capturar.</p>
      <form @submit.prevent="addAccount">
        <h3>Agregar cuenta</h3>
        <ErrorNotice :error="accountError" />
        <FormField v-slot="{ id }" label="Institución" :error="accountError?.fields.institution_code">
          <select :id="id" v-model="account.institution_code">
            <option v-for="(name, code) in INSTITUTION_NAMES" :key="code" :value="code">{{ name }}</option>
          </select>
        </FormField>
        <FormField v-slot="{ id, invalid }" label="Nombre" :error="accountError?.fields.alias">
          <input :id="id" v-model="account.alias" :aria-invalid="invalid" maxlength="60" required />
        </FormField>
        <FormField
          v-slot="{ id, invalid }" label="Últimos 4 dígitos (opcional)" :error="accountError?.fields.last4"
          hint="Nunca captures el número completo"
        >
          <input :id="id" v-model="account.last4" :aria-invalid="invalid" inputmode="numeric" maxlength="4" />
        </FormField>
        <button :disabled="busy">Agregar cuenta</button>
      </form>
    </section>

    <section class="card" aria-labelledby="etf-title">
      <h2 id="etf-title">ETF</h2>
      <ul v-if="instruments.length" class="list">
        <li v-for="i in instruments" :key="i.id">
          <strong>{{ i.name }}</strong> <span class="muted">{{ i.isin }}</span>
          <div v-for="l in i.listings" :key="l.id">{{ l.ticker }} · {{ MARKET_NAMES[l.market] }} · {{ l.currency }}</div>
        </li>
      </ul>
      <form @submit.prevent="addEtf">
        <h3>Agregar ETF</h3>
        <ErrorNotice :error="etfError" />
        <FormField
          v-if="instruments.length" v-slot="{ id }" label="ETF"
          hint="Si ya lo tienes en otro mercado, elígelo para no duplicarlo"
        >
          <select :id="id" v-model="etf.existing">
            <option value="">Nuevo ETF</option>
            <option v-for="i in instruments" :key="i.id" :value="i.id">{{ i.name }}</option>
          </select>
        </FormField>
        <template v-if="!etf.existing">
          <FormField v-slot="{ id, invalid }" label="Nombre del ETF" :error="etfError?.fields.name">
            <input :id="id" v-model="etf.name" :aria-invalid="invalid" maxlength="120" required />
          </FormField>
          <FormField v-slot="{ id, invalid }" label="ISIN (opcional)" :error="etfError?.fields.isin">
            <input :id="id" v-model="etf.isin" :aria-invalid="invalid" maxlength="12" />
          </FormField>
        </template>
        <div class="row">
          <FormField v-slot="{ id }" label="Mercado">
            <select :id="id" v-model="etf.market">
              <option v-for="(name, code) in MARKET_NAMES" :key="code" :value="code">{{ name }}</option>
            </select>
          </FormField>
          <FormField v-slot="{ id, invalid }" label="Clave" :error="etfError?.fields.ticker">
            <input :id="id" v-model="etf.ticker" :aria-invalid="invalid" maxlength="20" required />
          </FormField>
          <FormField v-slot="{ id }" label="Moneda del listado">
            <select :id="id" v-model="etf.currency"><option>MXN</option><option>USD</option></select>
          </FormField>
        </div>
        <button :disabled="busy">Agregar ETF</button>
      </form>
    </section>
  </div>
</template>
