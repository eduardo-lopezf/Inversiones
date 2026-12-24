/** Los importes llegan como texto. Aquí solo se les da formato, sin convertirlos a punto flotante. */

export function decimal(value: string | null, places?: number): string {
  if (value === null) return '—'
  const negative = value.startsWith('-')
  let [whole = '0', fraction = ''] = value.replace('-', '').split('.')
  if (places !== undefined) {
    const digits = fraction.padEnd(places + 1, '0')
    let scaled = BigInt(whole + digits.slice(0, places))
    if (digits.charAt(places) >= '5') scaled += 1n
    const text = scaled.toString().padStart(places + 1, '0')
    whole = text.slice(0, text.length - places)
    fraction = text.slice(text.length - places)
  }
  const grouped = whole.replace(/\B(?=(\d{3})+$)/g, ',')
  const isZero = !/[1-9]/.test(whole + fraction)
  return (negative && !isZero ? '-' : '') + grouped + (fraction ? `.${fraction}` : '')
}

export const money = (value: string | null, currency: string) =>
  value === null ? '—' : `${decimal(value, 2)} ${currency}`

export const percent = (value: string | null) => (value === null ? '—' : `${decimal(value, 2)} %`)

/** Quita $ y comas de millares bien colocadas. Lo ambiguo se deja igual para que se rechace. */
export function toPlain(typed: string): string {
  const text = typed.replace(/[\s$]/g, '')
  return /^-?\d{1,3}(,\d{3})+(\.\d+)?$/.test(text) ? text.replaceAll(',', '') : text
}

const months = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic']
/** Sin Date: una fecha contable no tiene zona horaria. */
export function day(iso: string): string {
  const [year, month, date] = iso.split('-')
  return `${date} ${months[Number(month) - 1]} ${year}`
}

export function plusDays(iso: string, days: number): string {
  const date = new Date(`${iso}T00:00:00Z`)
  date.setUTCDate(date.getUTCDate() + days)
  return date.toISOString().slice(0, 10)
}

/** Un instante, en la hora de la Ciudad de México. */
export const moment = (iso: string) =>
  new Intl.DateTimeFormat('es-MX', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'America/Mexico_City' })
    .format(new Date(iso))

export function today(): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Mexico_City' }).format(new Date())
}
