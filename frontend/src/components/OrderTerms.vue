<script setup lang="ts">
import type { Order } from '../api/client'
import { day, decimal, money } from '../format'
import { MARKET_NAMES } from '../ledger'
import { SIDE_NAMES } from '../orders'

defineProps<{ order: Order; account: string }>()
</script>

<template>
  <dl class="terms">
    <dt>Cuenta</dt><dd>{{ account }}</dd>
    <dt>Operación</dt><dd>{{ SIDE_NAMES[order.side] }}</dd>
    <dt>ETF</dt><dd>{{ order.ticker }} · {{ MARKET_NAMES[order.market] }}</dd>
    <dt>Títulos</dt><dd>{{ decimal(order.quantity) }}</dd>
    <dt>Precio límite</dt><dd>{{ decimal(order.limit_price) }} {{ order.currency }}</dd>
    <dt>Vigente hasta</dt><dd>{{ day(order.valid_until) }}</dd>
    <dt>{{ order.side === 'BUY' ? 'Costo máximo estimado' : 'Recibirías al menos' }}</dt>
    <dd>
      {{ money(order.cost.total, order.currency) }}
      <small class="muted block">
        {{ money(order.cost.gross, order.currency) }}, comisión {{ money(order.cost.commission, order.currency) }}, IVA
        {{ money(order.cost.vat, order.currency) }}
      </small>
      <small v-if="order.cost.fx_to_base" class="muted block">
        {{ money(order.cost.gross_mxn, 'MXN') }} a {{ decimal(order.cost.fx_to_base) }} del {{ day(order.cost.fx_date!) }},
        {{ order.cost.fx_source }}
      </small>
    </dd>
    <template v-if="order.sale_estimate">
      <dt>Ganancia estimada</dt><dd>{{ money(order.sale_estimate.gain, order.sale_estimate.currency) }}</dd>
      <dt>Impuesto estimado</dt>
      <dd>
        <template v-if="order.sale_estimate.tax !== null">
          {{ money(order.sale_estimate.tax, order.sale_estimate.currency) }}
          <small class="muted block">{{ order.sale_estimate.tax_source }}</small>
        </template>
        <template v-else>Falta la tasa o el costo de este ETF</template>
      </dd>
    </template>
  </dl>
</template>
