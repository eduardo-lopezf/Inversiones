import { shallowRef } from 'vue'
import type { Transaction } from './api/client'

/** Movimiento elegido en la lista para corregirlo en la pantalla de captura. */
export const correcting = shallowRef<Transaction | null>(null)
