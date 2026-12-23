<script setup lang="ts">
import { useId } from 'vue'

defineProps<{ label: string; error?: string; hint?: string }>()
const id = useId()
</script>

<template>
  <div class="field">
    <label :for="id">{{ label }}</label>
    <slot :id="id" :invalid="Boolean(error)" :describedby="error || hint ? `${id}-help` : undefined" />
    <small v-if="error || hint" :id="`${id}-help`" :class="{ wrong: error }">{{ error || hint }}</small>
  </div>
</template>
