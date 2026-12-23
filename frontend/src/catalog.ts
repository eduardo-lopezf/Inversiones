import { computed, ref } from 'vue'
import { api, type Account, type Instrument, type Listing } from './api/client'

export type ListedInstrument = Listing & { name: string }

/** Cuentas y ETF que necesitan varias pantallas. */
export function useCatalog() {
  const accounts = ref<Account[]>([])
  const instruments = ref<Instrument[]>([])
  const loaded = ref(false)
  const listings = computed<ListedInstrument[]>(() =>
    instruments.value.flatMap((i) => i.listings.map((l) => ({ ...l, name: i.name }))),
  )
  async function load() {
    ;[accounts.value, instruments.value] = await Promise.all([
      api<Account[]>('GET', '/accounts'), api<Instrument[]>('GET', '/instruments'),
    ])
    loaded.value = true
  }
  const alias = (id: string) => accounts.value.find((a) => a.id === id)?.alias ?? ''
  return { accounts, instruments, listings, loaded, load, alias }
}
