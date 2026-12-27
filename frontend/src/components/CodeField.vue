<script setup lang="ts">
import FormField from './FormField.vue'

defineProps<{ error?: string }>()
const code = defineModel<string>({ required: true })
</script>

<template>
  <FormField
    v-slot="{ id, invalid, describedby }" label="Código de 6 dígitos" :error="error"
    hint="El que muestra ahora tu aplicación de autenticación"
  >
    <input
      :id="id" v-model.trim="code" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" maxlength="6"
      :aria-invalid="invalid" :aria-describedby="describedby" required
    />
  </FormField>
</template>
