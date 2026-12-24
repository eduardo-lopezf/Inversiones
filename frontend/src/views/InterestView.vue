<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { asApiError, type ApiError } from '../api/client'
import { useCatalog } from '../catalog'
import CalendarCard from '../components/CalendarCard.vue'
import CertificatesCard from '../components/CertificatesCard.vue'
import ErrorNotice from '../components/ErrorNotice.vue'
import InterestCard from '../components/InterestCard.vue'
import RatesCard from '../components/RatesCard.vue'

const { accounts, load, loaded, alias } = useCatalog()
const error = ref<ApiError | null>(null)
// Una tasa nueva cambia los estimados del calendario
const rates = ref(0)
onMounted(() => load().catch((e) => (error.value = asApiError(e))))
</script>

<template>
  <h1>Intereses</h1>
  <ErrorNotice :error="error" />
  <template v-if="loaded">
    <CalendarCard :key="rates" :alias="alias" />
    <InterestCard />
    <CertificatesCard :accounts="accounts" :alias="alias" />
    <RatesCard @added="rates += 1" />
  </template>
</template>
