<script setup lang="ts">
import { ref } from 'vue'
import { api, asApiError, type Evidence } from '../api/client'
import FormField from './FormField.vue'

const props = defineProps<{ max: number; error?: string }>()
const ids = defineModel<string[]>({ required: true })
const names = ref<Record<string, string>>({})
const problem = ref('')
const busy = ref(false)

async function upload(event: Event) {
  const input = event.target as HTMLInputElement
  const files = [...(input.files ?? [])]
  problem.value = ''
  busy.value = true
  try {
    for (const file of files) {
      if (ids.value.length >= props.max) {
        problem.value = `Se admiten como máximo ${props.max}`
        break
      }
      if (file.size > 10 * 1024 * 1024) {
        problem.value = `${file.name} supera el máximo de 10 MB`
        continue
      }
      const data = new FormData()
      data.append('file', file)
      const saved = await api<Evidence>('POST', '/evidence', data)
      names.value[saved.id] = saved.original_name
      if (!ids.value.includes(saved.id)) ids.value = [...ids.value, saved.id]
    }
  } catch (e) { problem.value = asApiError(e).message } finally {
    busy.value = false
    // Permite elegir otra vez el mismo archivo
    input.value = ''
  }
}
const remove = (id: string) => (ids.value = ids.value.filter((other) => other !== id))
</script>

<template>
  <div>
    <FormField
      v-if="ids.length < max || problem" v-slot="{ id, describedby }" label="Evidencia (opcional)" :error="problem || error"
      hint="PNG, JPEG o PDF de hasta 10 MB. Se guarda en tu Mac y no se comparte con Claude"
    >
      <input
        :id="id" type="file" accept="image/png,image/jpeg,application/pdf" :multiple="max > 1" :disabled="busy"
        :aria-describedby="describedby" @change="upload"
      />
    </FormField>
    <ul v-if="ids.length" class="list" aria-label="Evidencias adjuntas">
      <li v-for="id in ids" :key="id" class="head">
        <a :href="`/api/v1/evidence/${id}`" download>{{ names[id] ?? 'Evidencia ya adjunta' }}</a>
        <button type="button" class="quiet" @click="remove(id)">Quitar</button>
      </li>
    </ul>
  </div>
</template>
