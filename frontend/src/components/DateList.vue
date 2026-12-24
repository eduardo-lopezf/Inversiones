<script setup lang="ts">
/** Fechas de pago en orden. La última es el vencimiento. */
defineProps<{ error?: string; maturityLocked?: boolean; canAdd?: boolean }>()
const dates = defineModel<string[]>({ required: true })

const set = (n: number, event: Event) =>
  (dates.value = dates.value.map((d, i) => (i === n ? (event.target as HTMLInputElement).value : d)))
const remove = (n: number) => (dates.value = dates.value.filter((_, i) => i !== n))
const add = () => (dates.value = [...dates.value.slice(0, -1), '', ...dates.value.slice(-1)])
const label = (n: number) => (n === dates.value.length - 1 ? 'Vencimiento' : `Pago ${n + 1}`)
</script>

<template>
  <div class="grid">
    <div v-for="(date, n) in dates" :key="n" class="field">
      <label :for="`pago-${n}`">{{ label(n) }}</label>
      <input
        :id="`pago-${n}`" type="date" :value="date" required :aria-invalid="Boolean(error)"
        :disabled="maturityLocked && n === dates.length - 1" @change="set(n, $event)"
      />
      <button v-if="canAdd && n < dates.length - 1" type="button" class="quiet" @click="remove(n)">
        Quitar pago {{ n + 1 }}
      </button>
    </div>
  </div>
  <button v-if="canAdd && dates.length < 120" type="button" class="quiet" @click="add">Agregar una fecha</button>
  <p v-if="error" class="bad">{{ error }}</p>
</template>
