<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api, asApiError, type ApiError, type Contract, type ScheduledPayment } from '../api/client'
import { useCatalog } from '../catalog'
import ContractForm from '../components/ContractForm.vue'
import ErrorNotice from '../components/ErrorNotice.vue'
import PaymentForm from '../components/PaymentForm.vue'
import { CONTRACT_STATUS, PAYMENT_STATUS, toPercent } from '../contracts'
import { day, decimal, money, today } from '../format'

const { accounts, load, loaded, alias } = useCatalog()
const contracts = ref<Contract[]>([])
// Datos que llegan desde una diferencia de conciliación
const { contrato, nuevo } = useRoute().query
const chosen = ref(typeof contrato === 'string' ? contrato : '')
const newAccount = typeof nuevo === 'string' ? nuevo : undefined
const mode = ref<'list' | 'new' | 'terms' | 'payment'>(newAccount ? 'new' : 'list')
const paying = ref('')
const error = ref<ApiError | null>(null)
const done = ref('')

const contract = computed(() => contracts.value.find((c) => c.id === chosen.value))
const next = (c: Contract) => c.schedule.find((i) => i.status === 'overdue' || i.status === 'expected')
const canPay = (i: ScheduledPayment) => i.status === 'overdue' || (i.status === 'expected' && i.scheduled_date <= today())
const title = computed(() => ({
  list: 'Contratos', new: 'Registrar contrato', terms: `Corregir ${contract.value?.alias}`,
  payment: `Registrar pago de ${contract.value?.alias}`,
})[mode.value])

async function refresh() {
  try {
    contracts.value = await api<Contract[]>('GET', '/contracts')
    error.value = null
  } catch (e) { error.value = asApiError(e) }
}
onMounted(async () => {
  try { await load() } catch (e) { error.value = asApiError(e); return }
  await refresh()
})

function show(to: typeof mode.value, date = '') {
  done.value = ''
  paying.value = date
  mode.value = to
}
async function saved(message: string, id = chosen.value) {
  await refresh()
  chosen.value = id
  mode.value = 'list'
  done.value = message
}
</script>

<template>
  <h1>{{ title }}</h1>
  <ErrorNotice :error="error" />
  <p v-if="done" role="status" class="notice good">{{ done }}</p>

  <p v-if="loaded && !accounts.length" class="notice warn">
    Primero agrega una cuenta en <RouterLink to="/catalogo">Cuentas y ETF</RouterLink>.
  </p>
  <ContractForm
    v-else-if="loaded && mode === 'new'" :accounts="accounts" :account-id="newAccount" @cancel="show('list')"
    @saved="(c) => saved('Contrato registrado en el libro', c.id)"
  />
  <ContractForm
    v-else-if="mode === 'terms' && contract" :accounts="accounts" :contract="contract" @cancel="show('list')"
    @saved="saved('Condiciones corregidas')"
  />
  <PaymentForm
    v-else-if="mode === 'payment' && contract" :contract="contract" :date="paying" @cancel="show('list')"
    @saved="saved('Pago registrado en el libro')"
  />

  <template v-else-if="loaded">
    <div class="actions"><button type="button" @click="show('new')">Registrar contrato</button></div>
    <div v-if="contracts.length" class="scroll card">
      <table>
        <thead>
          <tr><th>Contrato</th><th>Cuenta</th><th>Estado</th><th class="number">Capital</th><th class="number">Tasa</th>
            <th>Vencimiento</th><th>Siguiente pago</th></tr>
        </thead>
        <tbody>
          <tr v-for="c in contracts" :key="c.id">
            <th scope="row">
              <button type="button" class="quiet" :aria-expanded="c.id === chosen" @click="chosen = c.id === chosen ? '' : c.id">
                {{ c.alias }}
              </button>
              <small class="muted block">{{ c.product }} {{ c.masked_number }}</small>
            </th>
            <td>{{ alias(c.account_id) }}</td>
            <td :class="{ warn: c.status === 'overdue' }">{{ CONTRACT_STATUS[c.status] }}</td>
            <td class="number">{{ money(c.principal, c.currency) }}</td>
            <td class="number">{{ decimal(toPercent(c.terms.annual_rate)) }} %</td>
            <td class="nowrap">{{ day(c.maturity_date) }}</td>
            <td>
              <template v-if="next(c)">
                <span class="nowrap">{{ day(next(c)!.scheduled_date) }}</span>
                <small v-if="next(c)!.status === 'overdue'" class="warn block">Falta registrar</small>
              </template>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-else-if="!error" class="muted">Todavía no registras contratos.</p>

    <section v-if="contract" class="card" aria-labelledby="contract-title">
      <h2 id="contract-title">{{ contract.alias }}</h2>
      <dl class="grid figures">
        <div><dt>Capital vigente</dt><dd>{{ money(contract.principal, contract.currency) }}</dd></div>
        <div><dt>Capital inicial</dt><dd>{{ money(contract.initial_principal, contract.currency) }}</dd></div>
        <div><dt>Interés devengado estimado</dt><dd>{{ money(contract.accrued_interest, contract.currency) }}</dd></div>
      </dl>
      <p v-if="!contract.history_complete" class="muted">Se registró desde una fecha de corte: su historia no está completa.</p>
      <p v-if="contract.missing.length" class="notice warn">
        Sin tasa de retención para {{ contract.missing.join(', ') }}: esa retención no se puede estimar.
      </p>
      <div class="scroll">
        <table>
          <thead>
            <tr><th>Fecha programada</th><th>Estado</th><th class="number">Interés</th><th class="number">Retención</th>
              <th class="number">Neto</th><th class="number">Capital</th><th><span class="hidden">Acciones</span></th></tr>
          </thead>
          <tbody>
            <tr v-for="i in contract.schedule" :key="i.scheduled_date">
              <th scope="row" class="nowrap">
                {{ day(i.scheduled_date) }}<small v-if="i.is_maturity" class="muted block">Vencimiento</small>
              </th>
              <td :class="{ warn: i.status === 'overdue' }">
                {{ PAYMENT_STATUS[i.status] }}
                <small v-if="i.paid && i.paid.paid_on !== i.scheduled_date" class="muted block">El {{ day(i.paid.paid_on) }}</small>
              </td>
              <template v-if="i.paid">
                <td class="number">
                  {{ money(i.paid.gross, contract.currency) }}
                  <small v-if="i.paid.gross_difference !== '0'" class="warn block">
                    Diferencia: {{ money(i.paid.gross_difference, contract.currency) }}
                  </small>
                </td>
                <td class="number">
                  {{ money(i.paid.withholding, contract.currency) }}
                  <small v-if="i.paid.withholding_difference === null" class="muted block">Sin tasa para comparar</small>
                  <small v-else-if="i.paid.withholding_difference !== '0'" class="warn block">
                    Diferencia: {{ money(i.paid.withholding_difference, contract.currency) }}
                  </small>
                </td>
                <td class="number">{{ money(i.paid.net, contract.currency) }}</td>
              </template>
              <template v-else>
                <td v-for="(value, n) in [i.estimate?.gross, i.estimate?.withholding, i.estimate?.net]" :key="n" class="number muted">
                  {{ money(value ?? null, contract.currency) }}<small v-if="value" class="block">Estimado</small>
                </td>
              </template>
              <td class="number">
                <template v-if="i.principal !== '0'">{{ money(i.principal, contract.currency) }}<small class="muted block">Por devolver</small></template>
                <template v-else-if="i.paid && i.paid.principal !== '0'">{{ money(i.paid.principal, contract.currency) }}</template>
              </td>
              <td>
                <button
                  v-if="canPay(i)" type="button" class="quiet" :aria-label="`Registrar el pago del ${day(i.scheduled_date)}`"
                  @click="show('payment', i.scheduled_date)"
                >Registrar</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="actions">
        <button type="button" class="quiet" @click="show('payment')">Registrar otro pago o devolución</button>
        <button type="button" class="quiet" @click="show('terms')">Corregir condiciones</button>
        <RouterLink :to="{ path: '/movimientos', query: { contrato: contract.id } }">Ver sus movimientos</RouterLink>
      </div>
      <p class="muted">Para corregir un pago o cancelar el contrato, corrige sus movimientos.</p>
    </section>
  </template>
</template>
