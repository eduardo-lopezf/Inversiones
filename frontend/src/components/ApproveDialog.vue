<script setup lang="ts">
import { onMounted, ref, useTemplateRef } from 'vue'
import { api, asApiError, type ApiError, type Order } from '../api/client'
import CodeField from './CodeField.vue'
import ErrorNotice from './ErrorNotice.vue'
import OrderTerms from './OrderTerms.vue'

const props = defineProps<{ order: Order; account: string }>()
const emit = defineEmits<{ approved: [Order]; close: []; stale: [] }>()
const dialog = useTemplateRef<HTMLDialogElement>('dialog')
const code = ref('')
const error = ref<ApiError | null>(null)
const busy = ref(false)
onMounted(() => dialog.value?.showModal())

async function approve() {
  busy.value = true
  error.value = null
  try {
    // terms_id asegura que se aprueba justo lo que se ve aquí
    emit('approved', await api<Order>('POST', `/orders/${props.order.id}/approve`, { terms_id: props.order.terms_id, code: code.value }))
  } catch (e) {
    error.value = asApiError(e)
    if (error.value.code === 'terms_changed') emit('stale')
  } finally {
    busy.value = false
    code.value = ''
  }
}
</script>

<template>
  <dialog ref="dialog" aria-labelledby="approve-title" @close="emit('close')">
    <h2 id="approve-title">{{ order.mode === 'practice' ? 'Aprobar orden de práctica' : 'Aprobar orden' }}</h2>
    <OrderTerms :order="order" :account="account" />
    <p v-for="i in order.issues" :key="i.code" class="notice warn">{{ i.message }}</p>
    <p class="muted">Aprobarla no envía nada a tu institución: después la capturas tú.</p>
    <form @submit.prevent="approve">
      <CodeField v-model="code" :error="error?.fields.code" />
      <ErrorNotice :error="error" />
      <div class="actions">
        <button :disabled="busy">Aprobar esta orden</button>
        <button type="button" class="quiet" @click="dialog?.close()">Volver</button>
      </div>
    </form>
  </dialog>
</template>
