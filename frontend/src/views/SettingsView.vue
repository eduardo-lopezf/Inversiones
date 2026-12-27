<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { api, asApiError, type ApiError, type ApiToken, type AuditEvent } from '../api/client'
import ErrorNotice from '../components/ErrorNotice.vue'
import FormField from '../components/FormField.vue'
import SecondFactorCard from '../components/SecondFactorCard.vue'
import { moment, today } from '../format'

const ACTIONS: Record<string, string> = {
  'account.create': 'Cuenta agregada', 'instrument.create': 'ETF agregado', 'listing.create': 'Mercado de un ETF agregado',
  'transaction.confirm': 'Movimiento confirmado', 'transaction.correct': 'Movimiento corregido',
  'contract.create': 'Contrato registrado', 'contract.terms': 'Condiciones de un contrato corregidas',
  'withholding_rate.create': 'Tasa de retención agregada',
  'tax_certificate.create': 'Constancia capturada',
  'reconciliation.create': 'Conciliación guardada', 'reconciliation.recalculate': 'Conciliación recalculada',
  'evidence.create': 'Evidencia adjuntada', 'evidence.download': 'Evidencia abierta',
  'price.create': 'Precio capturado', 'fx_rate.create': 'Tipo de cambio capturado',
  'fx_rate.refresh': 'Tipo de cambio pedido a Banxico', 'session.login': 'Inicio de sesión', 'session.logout': 'Cierre de sesión',
  'api_token.create': 'Token creado', 'api_token.revoke': 'Token revocado',
  'second_factor.activate': 'Código de 6 dígitos activado', 'second_factor.replace': 'Código de 6 dígitos sustituido',
  'second_factor.recover': 'Código de recuperación usado', 'second_factor.code': 'Código de 6 dígitos',
  'second_factor.lock': 'Códigos bloqueados por 15 minutos', 'second_factor.reset': 'Código de 6 dígitos reiniciado',
  'trading.pause': 'Paro activado', 'trading.resume': 'Paro quitado',
  'trading.enable_real': 'Habilitar órdenes reales', 'trading.practice_reset': 'Práctica reiniciada',
  'trading.limits': 'Límites de órdenes', 'trading.fees': 'Comisión de una cuenta', 'trading.rules': 'Reglas de inversión',
  'trading.sale_tax_rate': 'Tasa de impuesto por venta', 'order.prepare': 'Preparar una orden',
  'order.terms': 'Cambiar una orden', 'order.approve': 'Aprobar una orden', 'order.capture': 'Indicar una orden capturada',
  'order.close': 'Cerrar una orden', 'order.fill': 'Registrar una ejecución',
  'order.practice_fill': 'Simular una ejecución', 'read.portfolio': 'Consultó el portafolio', 'read.income': 'Consultó dividendos', 'read.accounts': 'Consultó cuentas',
  'read.transactions': 'Consultó movimientos', 'read.reconciliations': 'Consultó conciliaciones',
  'read.instruments': 'Buscó ETF', 'read.contracts': 'Consultó contratos',
  'read.payment_calendar': 'Consultó el calendario de pagos', 'read.interest': 'Consultó intereses',
  'read.trading_settings': 'Consultó reglas y límites', 'read.orders': 'Consultó órdenes',
  'read.order_proposal': 'Calculó una propuesta', 'order_proposal.prepare': 'Propuesta preparada',
}

const tokens = ref<ApiToken[]>([])
const events = ref<AuditEvent[]>([])
const loaded = ref(false)
const loadError = ref<ApiError | null>(null)
const error = ref<ApiError | null>(null)
const busy = ref(false)
const created = ref('')
const copied = ref(false)
const revoking = ref('')

function inDays(days: number): string {
  const date = new Date(`${today()}T12:00:00Z`)
  date.setUTCDate(date.getUTCDate() + days)
  return date.toISOString().slice(0, 10)
}
const form = reactive({ name: 'Claude', expires: inDays(90), can_prepare: false })
const names = computed(() => new Map(tokens.value.map((t) => [t.id, t.name])))

function state(token: ApiToken): string {
  if (token.revoked_at) return 'Revocado'
  return new Date(token.expires_at) <= new Date() ? 'Vencido' : 'Activo'
}
const actor = (e: AuditEvent) =>
  e.actor_type === 'user' ? 'Tú' : e.actor_type === 'system' ? 'Sistema' : `Token ${names.value.get(e.actor_id ?? '') ?? ''}`
const action = (e: AuditEvent) =>
  e.action.startsWith('denied.') ? 'Intentó una operación no permitida' : (ACTIONS[e.action] ?? e.action)

async function refresh() {
  try {
    [tokens.value, events.value] = await Promise.all([
      api<ApiToken[]>('GET', '/api-tokens'), api<AuditEvent[]>('GET', '/audit-events?limit=100'),
    ])
    loaded.value = true
    loadError.value = null
  } catch (e) { loadError.value = asApiError(e) }
}
onMounted(refresh)

async function run(work: () => Promise<void>) {
  busy.value = true
  error.value = null
  try { await work(); await refresh() } catch (e) { error.value = asApiError(e) } finally { busy.value = false }
}
const create = () => run(async () => {
  created.value = ''
  // Vence al terminar ese día en la Ciudad de México
  const expires_at = `${form.expires}T23:59:59-06:00`
  created.value = (await api<{ token: string }>('POST', '/api-tokens', {
    name: form.name, expires_at, can_prepare: form.can_prepare,
  })).token
  form.can_prepare = false
  copied.value = false
})
const revoke = (id: string) => run(async () => {
  await api('DELETE', `/api-tokens/${id}`)
  revoking.value = ''
})
async function copy() {
  try { await navigator.clipboard.writeText(created.value); copied.value = true } catch { copied.value = false }
}
</script>

<template>
  <h1>Configuración</h1>
  <ErrorNotice :error="loadError" />
  <section class="card" aria-labelledby="tokens-title">
    <h2 id="tokens-title">Acceso de Claude</h2>
    <p>
      Un token permite a Claude consultar tu portafolio y, solo si lo eliges, preparar órdenes. Nunca puede aprobarlas,
      registrar movimientos ni cambiar tus reglas, límites o el paro. Lo que Claude consulte se envía a Anthropic para
      responderte. No incluye evidencias ni números de cuenta completos.
    </p>
    <ErrorNotice v-if="!error?.fields.name && !error?.fields.expires_at" :error="error" />
    <div v-if="created" class="notice good" role="status">
      <strong>Token creado. Cópialo ahora: no se volverá a mostrar.</strong>
      <FormField v-slot="{ id }" label="Token"><input :id="id" :value="created" readonly /></FormField>
      <div class="actions">
        <button type="button" @click="copy">{{ copied ? 'Copiado' : 'Copiar' }}</button>
        <button type="button" class="quiet" @click="created = ''">Ya lo guardé</button>
      </div>
      <p>Después ejecuta <code>./scripts/mcp-token.sh</code> en la Terminal y pégalo ahí.</p>
    </div>
    <div v-if="tokens.length" class="scroll">
      <table>
        <thead><tr><th>Nombre</th><th>Permiso</th><th>Estado</th><th>Vence</th><th>Último uso</th><th>Acción</th></tr></thead>
        <tbody>
          <tr v-for="t in tokens" :key="t.id">
            <th scope="row">{{ t.name }}</th>
            <td>{{ t.can_prepare ? 'Consultar y preparar órdenes' : 'Solo consultar' }}</td>
            <td>{{ state(t) }}</td>
            <td class="nowrap">{{ moment(t.expires_at) }}</td>
            <td class="nowrap">{{ t.last_used_at ? moment(t.last_used_at) : 'Nunca' }}</td>
            <td class="nowrap">
              <template v-if="state(t) === 'Activo'">
                <button v-if="revoking !== t.id" type="button" class="quiet" @click="revoking = t.id">Revocar</button>
                <span v-else>
                  <button type="button" :disabled="busy" @click="revoke(t.id)">Sí, revocar</button>
                  <button type="button" class="quiet" @click="revoking = ''">Cancelar</button>
                </span>
              </template>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-else-if="loaded" class="muted">Claude todavía no tiene acceso.</p>
    <form @submit.prevent="create">
      <h3>Crear token</h3>
      <div class="grid">
        <FormField v-slot="{ id, invalid }" label="Nombre" :error="error?.fields.name">
          <input :id="id" v-model="form.name" :aria-invalid="invalid" maxlength="80" required />
        </FormField>
        <FormField v-slot="{ id, invalid }" label="Vence" :error="error?.fields.expires_at" hint="Máximo un año">
          <input :id="id" v-model="form.expires" :aria-invalid="invalid" type="date" :min="today()" :max="inDays(365)" required />
        </FormField>
      </div>
      <label class="check"><input v-model="form.can_prepare" type="checkbox" /> Permitir que prepare órdenes</label>
      <p v-if="form.can_prepare" class="notice warn">
        Claude podrá dejar órdenes en espera, hasta 20 a la vez y dentro de tus límites. Cada una necesita que la apruebes aquí
        con tu código de 6 dígitos. No se lo escribas en una conversación.
      </p>
      <button :disabled="busy">Crear token</button>
    </form>
  </section>

  <SecondFactorCard @changed="refresh" />

  <section class="card" aria-labelledby="audit-title">
    <h2 id="audit-title">Actividad reciente</h2>
    <p class="muted">Las últimas 100 acciones, incluidas las consultas de Claude.</p>
    <div v-if="events.length" class="scroll">
      <table>
        <thead><tr><th>Fecha</th><th>Quién</th><th>Acción</th><th>Resultado</th></tr></thead>
        <tbody>
          <tr v-for="e in events" :key="e.id" :class="{ 'wrong-row': e.outcome === 'denied' }">
            <td class="nowrap">{{ moment(e.occurred_at) }}</td>
            <td>{{ actor(e) }}</td>
            <td>{{ action(e) }}</td>
            <td>{{ e.outcome === 'denied' ? 'Rechazado' : 'Correcto' }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>
