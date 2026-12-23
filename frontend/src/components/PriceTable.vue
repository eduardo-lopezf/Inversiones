<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { api, asApiError, type ApiError, type ListingQuote, type Quote } from '../api/client'
import type { ListedInstrument } from '../catalog'
import { day, decimal, today, toPlain } from '../format'
import { MARKET_NAMES } from '../ledger'
import ErrorNotice from './ErrorNotice.vue'
import FormField from './FormField.vue'

defineProps<{ listings: ListedInstrument[] }>()
const prices = ref<Record<string, Quote>>({})
const fx = ref<Quote | null>(null)
const typed = reactive<Record<string, string>>({})
const wrong = ref<Record<string, string>>({})
const form = reactive({ date: today(), source: 'Bancanet', rate: '' })
const error = ref<ApiError | null>(null)
const message = ref('')
const busy = ref(false)
const RATE = 'rate'

async function load() {
  const [found, rate] = await Promise.all([
    api<ListingQuote[]>('GET', '/prices'), api<Quote | null>('GET', '/fx-rates'),
  ])
  prices.value = Object.fromEntries(found.map((p) => [p.listing_id, p]))
  fx.value = rate
}
onMounted(() => load().catch((e) => (error.value = asApiError(e))))

/** Cada valor se guarda por separado: uno rechazado se queda en pantalla y no detiene a los demás. */
async function save() {
  busy.value = true
  error.value = null
  message.value = ''
  wrong.value = {}
  let saved = 0
  const send = async (key: string, field: string, request: () => Promise<unknown>, clear: () => void) => {
    try {
      await request()
      clear()
      saved += 1
    } catch (e) {
      const problem = asApiError(e)
      if (problem.fields[field]) wrong.value[key] = problem.fields[field]
      else error.value = problem
    }
  }
  for (const [id, value] of Object.entries(typed)) {
    if (!value.trim()) continue
    const body = { listing_id: id, price_date: form.date, value: toPlain(value), source: form.source }
    await send(id, 'value', () => api('POST', '/prices', body), () => delete typed[id])
  }
  if (form.rate.trim()) {
    const body = { rate_date: form.date, rate: toPlain(form.rate), source: form.source }
    await send(RATE, 'rate', () => api('POST', '/fx-rates', body), () => (form.rate = ''))
  }
  if (saved) message.value = saved === 1 ? 'Se guardó 1 valor.' : `Se guardaron ${saved} valores.`
  try { await load() } catch (e) { error.value = asApiError(e) } finally { busy.value = false }
}

async function refreshFix() {
  busy.value = true
  error.value = null
  message.value = ''
  try {
    const { added } = await api<{ added: number }>('POST', '/fx-rates/refresh')
    message.value = added ? 'Tipo de cambio de Banxico actualizado.' : 'Ya tienes el último tipo de cambio de Banxico.'
    await load()
  } catch (e) { error.value = asApiError(e) } finally { busy.value = false }
}
</script>

<template>
  <section id="precios" class="card" aria-labelledby="prices-title">
    <h2 id="prices-title">Precios y tipo de cambio</h2>
    <form @submit.prevent="save">
      <p>Escribe los precios de cierre de una misma fecha. Deja vacío lo que no quieras cambiar.</p>
      <ErrorNotice :error="error" />
      <p v-if="message" role="status" class="notice good">{{ message }}</p>
      <div class="grid">
        <FormField v-slot="{ id, invalid }" label="Fecha del precio" :error="error?.fields.price_date ?? error?.fields.rate_date">
          <input :id="id" v-model="form.date" type="date" :max="today()" :aria-invalid="invalid" required />
        </FormField>
        <FormField v-slot="{ id, invalid }" label="Dónde lo viste" :error="error?.fields.source">
          <input :id="id" v-model="form.source" maxlength="60" :aria-invalid="invalid" required />
        </FormField>
      </div>
      <div class="scroll">
        <table>
          <thead><tr><th>Dato</th><th>Último registrado</th><th>Nuevo</th></tr></thead>
          <tbody>
            <tr v-for="l in listings" :key="l.id">
              <th scope="row">{{ l.ticker }} <span class="muted">{{ MARKET_NAMES[l.market] }}</span></th>
              <td>
                <template v-if="prices[l.id]">
                  {{ decimal(prices[l.id]!.value) }} {{ l.currency }}
                  <small class="muted block">{{ day(prices[l.id]!.date) }} · {{ prices[l.id]!.source }}</small>
                </template>
                <span v-else class="muted">Sin precio</span>
              </td>
              <td>
                <input
                  v-model="typed[l.id]" inputmode="decimal" autocomplete="off" class="price"
                  :aria-label="`Precio de ${l.ticker} (${MARKET_NAMES[l.market]}) en ${l.currency}`"
                  :aria-invalid="Boolean(wrong[l.id])"
                />
                <small v-if="wrong[l.id]" class="bad block">{{ wrong[l.id] }}</small>
              </td>
            </tr>
            <tr>
              <th scope="row">MXN por USD</th>
              <td>
                <template v-if="fx">
                  {{ decimal(fx.value) }}
                  <small class="muted block">{{ day(fx.date) }} · {{ fx.source }}</small>
                </template>
                <span v-else class="muted">Sin tipo de cambio</span>
              </td>
              <td>
                <input
                  v-model="form.rate" inputmode="decimal" autocomplete="off" class="price"
                  aria-label="Tipo de cambio, MXN por USD" :aria-invalid="Boolean(wrong[RATE])"
                />
                <small v-if="wrong[RATE]" class="bad block">{{ wrong[RATE] }}</small>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="actions">
        <button :disabled="busy">Guardar precios</button>
        <button type="button" class="quiet" :disabled="busy" @click="refreshFix">Actualizar con Banxico</button>
      </div>
    </form>
  </section>
</template>
