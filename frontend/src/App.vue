<script setup lang="ts">
import { ref } from 'vue'
import { api, asApiError, signedIn } from './api/client'

const error = ref('')
async function logout() {
  error.value = ''
  try { await api('DELETE', '/session') } catch (e) { error.value = asApiError(e).message }
}
</script>

<template>
  <header v-if="signedIn">
    <strong>Inversiones</strong>
    <nav aria-label="Principal">
      <RouterLink to="/">Portafolio</RouterLink>
      <RouterLink to="/contratos">Contratos</RouterLink>
      <RouterLink to="/intereses">Intereses</RouterLink>
      <RouterLink to="/ordenes">Órdenes</RouterLink>
      <RouterLink to="/reglas">Reglas y límites</RouterLink>
      <RouterLink to="/capturar">Capturar</RouterLink>
      <RouterLink to="/movimientos">Movimientos</RouterLink>
      <RouterLink to="/conciliar">Conciliar</RouterLink>
      <RouterLink to="/catalogo">Cuentas y ETF</RouterLink>
      <RouterLink to="/configuracion">Configuración</RouterLink>
    </nav>
    <button type="button" class="quiet" @click="logout">Cerrar sesión</button>
  </header>
  <main>
    <p v-if="error" role="alert" class="notice bad">{{ error }}</p>
    <RouterView />
  </main>
</template>
