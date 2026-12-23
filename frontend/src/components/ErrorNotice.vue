<script setup lang="ts">
import type { ApiError } from '../api/client'

defineProps<{ error: ApiError | null }>()
</script>

<template>
  <div v-if="error" role="alert" class="notice bad">
    <strong>{{ error.message }}</strong>
    <p v-if="error.detail">{{ error.detail }}</p>
  </div>
</template>
