<script setup lang="ts">
import { ref } from 'vue'
import type { Draft } from '../api/client'
import { decimal, money } from '../format'
import { MARKET_NAMES } from '../ledger'

defineProps<{ draft: Draft; busy: boolean }>()
const emit = defineEmits<{ confirm: [acceptDuplicates: boolean]; back: [] }>()
const accepted = ref(false)
</script>

<template>
  <section class="card" aria-labelledby="preview-title">
    <h2 id="preview-title">Vista previa</h2>
    <p>Todavía no se registra nada. Revisa cómo quedaría tu cuenta.</p>
    <div class="scroll">
      <table>
        <thead><tr><th>Concepto</th><th class="number">Antes</th><th class="number">Después</th></tr></thead>
        <tbody>
          <template v-for="p in draft.effect.positions" :key="p.listing_id">
            <tr>
              <th scope="row">Títulos de {{ p.ticker }} ({{ MARKET_NAMES[p.market] }})</th>
              <td class="number">{{ decimal(p.quantity_before) }}</td>
              <td class="number">{{ decimal(p.quantity_after) }}</td>
            </tr>
            <tr>
              <th scope="row">Costo de {{ p.ticker }}</th>
              <td class="number">{{ money(p.cost_before, p.currency) }}</td>
              <td class="number">{{ money(p.cost_after, p.currency) }}</td>
            </tr>
          </template>
          <template v-for="c in draft.effect.contracts" :key="c.contract_id ?? 'nuevo'">
            <tr>
              <th scope="row">Capital de {{ c.alias }}</th>
              <td class="number">{{ money(c.principal_before, c.currency) }}</td>
              <td class="number">{{ money(c.principal_after, c.currency) }}</td>
            </tr>
            <tr v-if="c.interest !== '0' || c.withholding !== '0'">
              <th scope="row">Pagos de {{ c.alias }}</th>
              <td class="number">—</td>
              <td class="number">
                {{ money(c.interest, c.currency) }} de interés
                <small class="muted block">{{ money(c.withholding, c.currency) }} de retención</small>
              </td>
            </tr>
          </template>
          <tr v-for="c in draft.effect.cash" :key="c.currency">
            <th scope="row">Efectivo {{ c.currency }}</th>
            <td class="number">{{ money(c.total_before, c.currency) }}</td>
            <td class="number">{{ money(c.total_after, c.currency) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <ul v-if="draft.warnings.length" class="notice warn">
      <li v-for="w in draft.warnings" :key="w">{{ w }}</li>
    </ul>
    <div v-if="draft.deviations.length" class="notice warn">
      <strong>Difiere de la orden que aprobaste. Si así ocurrió, regístralo: es un hecho.</strong>
      <ul><li v-for="d in draft.deviations" :key="d">{{ d }}</li></ul>
    </div>
    <div v-if="draft.possible_duplicates.length" class="notice warn">
      <strong>Posible duplicado: ya registraste algo igual o para la misma fecha</strong>
      <label class="check"><input v-model="accepted" type="checkbox" /> No está repetido, registrarlo también</label>
    </div>
    <div class="actions">
      <button
        type="button" :disabled="busy || (draft.possible_duplicates.length > 0 && !accepted)"
        @click="emit('confirm', accepted)"
      >Confirmar</button>
      <button type="button" class="quiet" :disabled="busy" @click="emit('back')">Volver a editar</button>
    </div>
  </section>
</template>
