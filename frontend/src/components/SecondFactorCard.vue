<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api, asApiError, type ApiError, type SecondFactor } from '../api/client'
import { moment } from '../format'
import CodeField from './CodeField.vue'
import ErrorNotice from './ErrorNotice.vue'
import FormField from './FormField.vue'

const emit = defineEmits<{ changed: [] }>()
const state = ref<SecondFactor | null>(null)
const activation = ref<{ secret: string; qr: string[]; expires_at: string } | null>(null)
const recovery = ref<string[]>([])
const password = ref('')
const proof = ref<'code' | 'recovery_code'>('code')
const code = ref('')
const recoveryCode = ref('')
const error = ref<ApiError | null>(null)
const busy = ref(false)

const load = async () => { state.value = await api<SecondFactor>('GET', '/second-factor') }
onMounted(() => load().catch((e) => (error.value = asApiError(e))))
const locked = computed(() => Boolean(state.value?.locked_until && new Date(state.value.locked_until) > new Date()))
/** Los cuadros oscuros del QR. Se dibuja aquí: la clave no pasa por ningún otro servicio. */
const modules = computed(() => (activation.value?.qr ?? [])
  .flatMap((row, y) => [...row].map((cell, x) => (cell === '1' ? `M${x + 4} ${y + 4}h1v1h-1z` : ''))).join(''))
const side = computed(() => (activation.value?.qr.length ?? 0) + 8)

async function run(work: () => Promise<void>) {
  busy.value = true
  error.value = null
  try { await work() } catch (e) { error.value = asApiError(e) } finally {
    busy.value = false
    code.value = ''
    await load().catch(() => {})
    emit('changed')
  }
}
const start = () => run(async () => {
  const evidence = !state.value?.active ? {}
    : proof.value === 'code' ? { code: code.value } : { recovery_code: recoveryCode.value.trim() }
  recovery.value = []
  activation.value = await api('POST', '/second-factor', { password: password.value, ...evidence })
  password.value = recoveryCode.value = ''
})
const confirm = () => run(async () => {
  recovery.value = (await api<{ recovery_codes: string[] }>('POST', '/second-factor/confirm', { code: code.value })).recovery_codes
  activation.value = null
})
</script>

<template>
  <section class="card" aria-labelledby="factor-title">
    <h2 id="factor-title">Segundo factor</h2>
    <p>
      Una aplicación de autenticación en tu teléfono genera un código distinto cada 30 segundos. Lo necesitas para aprobar
      órdenes, ampliar límites y quitar el paro. Claude no puede generarlo: <strong>no se lo escribas en una conversación</strong>.
    </p>
    <ErrorNotice :error="error" />
    <div v-if="recovery.length" class="notice good" role="status">
      <strong>Código activado. Guarda ahora estos códigos de recuperación: no se volverán a mostrar.</strong>
      <p>Cada uno sirve una vez, para activar otro teléfono si pierdes este. Guárdalos en tu gestor de contraseñas.</p>
      <ul><li v-for="r in recovery" :key="r"><code>{{ r }}</code></li></ul>
      <button type="button" class="quiet" @click="recovery = []">Ya los guardé</button>
    </div>
    <template v-if="state">
      <p v-if="state.active">
        Activo. Te quedan {{ state.recovery_codes_left }} códigos de recuperación.
        <small class="muted block">Desde {{ moment(state.activated_at!) }}</small>
      </p>
      <p v-else class="muted">Todavía no está activo.</p>
      <p v-if="locked" class="notice warn">
        Hubo demasiados códigos incorrectos. Podrás intentarlo de nuevo a partir de esta hora: {{ moment(state.locked_until!) }}
      </p>
    </template>

    <form v-if="activation" @submit.prevent="confirm">
      <h3>Agrega la clave a tu aplicación</h3>
      <p>Escanea el código o escribe la clave antes de esta hora: {{ moment(activation.expires_at) }}</p>
      <svg class="qr" :viewBox="`0 0 ${side} ${side}`" role="img" aria-label="Código QR con la clave" shape-rendering="crispEdges">
        <path :d="modules" fill="currentColor" />
      </svg>
      <FormField v-slot="{ id }" label="Clave"><input :id="id" :value="activation.secret" readonly /></FormField>
      <CodeField v-model="code" :error="error?.fields.code" />
      <div class="actions">
        <button :disabled="busy">Confirmar activación</button>
        <button type="button" class="quiet" @click="activation = null">Cancelar</button>
      </div>
    </form>
    <component :is="state.active ? 'details' : 'div'" v-else-if="state">
      <summary v-if="state.active">Cambiar de teléfono</summary>
      <form @submit.prevent="start">
        <div class="grid">
          <FormField v-slot="{ id, invalid }" label="Tu contraseña de esta aplicación" :error="error?.fields.password">
            <input
              :id="id" v-model="password" type="password" autocomplete="current-password" required :aria-invalid="invalid"
            />
          </FormField>
          <template v-if="state.active">
            <FormField v-slot="{ id }" label="Comprobar con">
              <select :id="id" v-model="proof">
                <option value="code">El código del teléfono actual</option>
                <option value="recovery_code">Un código de recuperación</option>
              </select>
            </FormField>
            <CodeField v-if="proof === 'code'" v-model="code" :error="error?.fields.code" />
            <FormField v-else v-slot="{ id, invalid }" label="Código de recuperación" :error="error?.fields.recovery_code">
              <input :id="id" v-model="recoveryCode" autocomplete="off" required :aria-invalid="invalid" />
            </FormField>
          </template>
        </div>
        <button :disabled="busy">{{ state.active ? 'Activar otro teléfono' : 'Activar' }}</button>
      </form>
    </component>
  </section>
</template>
