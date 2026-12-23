<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { api, asApiError, type ApiError } from '../api/client'
import ErrorNotice from '../components/ErrorNotice.vue'
import FormField from '../components/FormField.vue'

const router = useRouter()
const email = ref('')
const password = ref('')
const error = ref<ApiError | null>(null)
const busy = ref(false)

async function submit() {
  busy.value = true
  error.value = null
  try {
    await api('POST', '/session', { email: email.value, password: password.value })
    await router.push('/')
  } catch (e) {
    error.value = asApiError(e)
    password.value = ''
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <form class="card narrow" @submit.prevent="submit">
    <h1>Inversiones</h1>
    <p>Usa la cuenta que creaste para esta aplicación, no la de Bancanet.</p>
    <ErrorNotice :error="error" />
    <FormField v-slot="{ id }" label="Correo">
      <input :id="id" v-model="email" type="email" autocomplete="username" required />
    </FormField>
    <FormField v-slot="{ id }" label="Contraseña">
      <input :id="id" v-model="password" type="password" autocomplete="current-password" required />
    </FormField>
    <button :disabled="busy">Entrar</button>
  </form>
</template>
