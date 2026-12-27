<script setup lang="ts">
import type { ProposedOrder } from '../api/client'
import { day, decimal, money } from '../format'
import { MARKET_NAMES } from '../ledger'
import { SIDE_NAMES } from '../orders'

defineProps<{ orders: ProposedOrder[] }>()
</script>

<template>
  <div class="scroll">
    <table>
      <thead>
        <tr><th>Orden</th><th class="number">Títulos</th><th class="number">Precio límite</th><th class="number">Total con costos</th></tr>
      </thead>
      <tbody>
        <tr v-for="o in orders" :key="o.listing_id">
          <th scope="row">{{ SIDE_NAMES[o.side] }} de {{ o.ticker }} <span class="muted">{{ MARKET_NAMES[o.market] }}</span></th>
          <td class="number">{{ decimal(o.quantity) }}</td>
          <td class="number">{{ money(o.limit_price, o.cost.currency) }}</td>
          <td class="number">
            {{ money(o.cost.total, o.cost.currency) }}
            <small v-if="o.cost.fx_to_base" class="muted block">{{ money(o.cost.gross_mxn, 'MXN') }} sin costos</small>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
  <template v-for="o in orders" :key="o.listing_id">
    <p v-if="o.sale_estimate">
      Venta de {{ o.ticker }}: ganancia estimada
      <strong>{{ o.sale_estimate.gain === null ? 'desconocida, falta el costo' : money(o.sale_estimate.gain, o.sale_estimate.currency) }}</strong>,
      impuesto estimado
      <strong>{{ o.sale_estimate.tax === null ? 'desconocido, falta la tasa o el costo' : money(o.sale_estimate.tax, o.sale_estimate.currency) }}</strong>.
      <small class="muted block">
        <template v-if="o.sale_estimate.tax_rate !== null">
          Tasa de {{ o.sale_estimate.tax_country }} desde el {{ day(o.sale_estimate.tax_valid_from!) }}: {{ o.sale_estimate.tax_source }}.
        </template>
        No considera el ajuste del costo por inflación.
      </small>
    </p>
  </template>
</template>
