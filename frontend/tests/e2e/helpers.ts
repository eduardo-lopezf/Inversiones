import { createHmac } from 'node:crypto'
import { expect, type Page } from '@playwright/test'
import { day } from '../../src/format'

export const field = (page: Page, label: string | RegExp) =>
  typeof label === 'string' ? page.getByLabel(label, { exact: true }) : page.getByLabel(label)

/** Cada recorrido tiene su usuario, y por lo tanto su propio espacio. scripts/test.sh los crea. */
export const email = (user: 'registro' | 'conciliacion' | 'valuacion' | 'tokens' | 'volumen' | 'contratos' | 'contratos-conciliacion' | 'intereses' | 'limites' | 'ordenes' | 'propuestas') => `${user}@${process.env.E2E_DOMAIN}`

export async function login(page: Page, user: Parameters<typeof email>[0]) {
  await page.goto('/entrar')
  await field(page, 'Correo').fill(email(user))
  await field(page, 'Contraseña').fill(process.env.E2E_PASSWORD!)
  await page.getByRole('button', { name: 'Entrar' }).click()
  await expect(page.getByRole('heading', { name: 'Portafolio' })).toBeVisible()
}

export async function fill(page: Page, type: string, date: string, values: Record<string, string>) {
  await field(page, 'Tipo de movimiento').selectOption({ label: type })
  await field(page, 'Fecha de operación').fill(date)
  for (const [label, value] of Object.entries(values)) {
    const control = field(page, label)
    if (label === 'Cuenta' || label.startsWith('ETF')) await control.selectOption({ label: value })
    else await control.fill(value)
  }
  // Con una sola cuenta, la pantalla la elige al terminar de cargar
  await expect(field(page, 'Cuenta')).not.toHaveValue('')
  await page.getByRole('button', { name: 'Ver efecto' }).click()
}

export async function expectRow(page: Page, name: string, ...cells: (string | RegExp)[]) {
  const row = page.getByRole('row').filter({ has: page.getByRole('rowheader', { name, exact: true }) })
  await expect(row.getByRole('cell')).toHaveText(cells)
}

export async function confirm(page: Page) {
  await page.getByRole('button', { name: 'Confirmar' }).click()
  await expect(page.getByRole('status')).toContainText('en el libro')
}

/** Abre un contrato nuevo y calcula sus pagos. */
export async function conditions(page: Page, values: Record<string, string>) {
  await page.getByRole('button', { name: 'Registrar contrato' }).click()
  for (const [label, value] of Object.entries(values)) {
    if (label === 'Producto') await field(page, label).selectOption(value)
    else await field(page, label).fill(value)
  }
  await page.getByRole('button', { name: 'Calcular pagos' }).click()
}
export const paid = (page: Page, date: string) => field(page, `Pagado el ${day(date)}`)

/** Cuenta de BIM con el PRLV cobrado y el CEDE de specs/002-renta-fija-bim/quickstart.md. */
export async function referenceCase(page: Page, cedePayments: string[]) {
  await page.getByRole('link', { name: 'Cuentas y ETF' }).click()
  await field(page, 'Institución').selectOption('BIM')
  await field(page, 'Nombre').fill('BIM demo')
  await page.getByRole('button', { name: 'Agregar cuenta' }).click()
  await expect(page.getByText('BIM demo')).toBeVisible()
  await page.getByRole('link', { name: 'Capturar', exact: true }).click()
  await fill(page, 'Depósito', '2026-01-15', { Importe: '250000' })
  await confirm(page)

  await page.getByRole('link', { name: 'Contratos' }).click()
  await conditions(page, {
    Producto: 'PRLV', 'Nombre del contrato': 'PRLV enero', 'Capital (MXN)': '100000', 'Tasa anual bruta (%)': '10',
    'Fecha de inicio': '2026-01-15', 'Fecha de vencimiento': '2026-04-16',
  })
  await paid(page, '2026-04-16').check()
  await page.getByRole('button', { name: 'Ver efecto' }).click()
  await confirm(page)
  await conditions(page, {
    Producto: 'CEDE', 'Nombre del contrato': 'CEDE enero', 'Capital (MXN)': '120000', 'Tasa anual bruta (%)': '9',
    'Fecha de inicio': '2026-01-15', 'Fecha de vencimiento': '2027-01-15',
  })
  for (const date of cedePayments) await paid(page, date).check()
  await page.getByRole('button', { name: 'Ver efecto' }).click()
  await confirm(page)
}

/** La aplicación de autenticación (RFC 6238). Cada código sirve una vez y se acepta uno antes o después del actual. */
export function phone(secret: string) {
  const bits = [...secret].map((c) => 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'.indexOf(c).toString(2).padStart(5, '0')).join('')
  const key = Buffer.from((bits.match(/.{8}/g) ?? []).map((byte) => parseInt(byte, 2)))
  let last = 0
  return async function code(): Promise<string> {
    const now = () => Date.now() / 30_000
    // El anterior solo si no está por vencer
    last = Math.max(last + 1, Math.floor(now()) - (now() % 1 < 0.7 ? 1 : 0))
    while (Math.floor(now()) + 1 < last) await new Promise((done) => setTimeout(done, 500))
    const counter = Buffer.alloc(8)
    counter.writeBigUInt64BE(BigInt(last))
    const hash = createHmac('sha1', key).update(counter).digest()
    const value = hash.readUInt32BE(hash[19]! & 15) & 0x7fffffff
    return String(value % 1_000_000).padStart(6, '0')
  }
}

/** Reúne errores de la página, de Vue y bloqueos de la política de contenido. */
export function watchProblems(page: Page): string[] {
  const problems: string[] = []
  page.on('pageerror', (e) => problems.push(e.message))
  page.on('console', (m) => { if (/Content Security Policy|Vue warn/i.test(m.text())) problems.push(m.text()) })
  return problems
}
