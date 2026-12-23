import { expect, type Page } from '@playwright/test'

export const field = (page: Page, label: string | RegExp) =>
  typeof label === 'string' ? page.getByLabel(label, { exact: true }) : page.getByLabel(label)

/** Cada recorrido tiene su usuario, y por lo tanto su propio espacio. scripts/test.sh los crea. */
export const email = (user: 'registro' | 'conciliacion' | 'valuacion' | 'tokens' | 'volumen') => `${user}@${process.env.E2E_DOMAIN}`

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

/** Reúne errores de la página, de Vue y bloqueos de la política de contenido. */
export function watchProblems(page: Page): string[] {
  const problems: string[] = []
  page.on('pageerror', (e) => problems.push(e.message))
  page.on('console', (m) => { if (/Content Security Policy|Vue warn/i.test(m.text())) problems.push(m.text()) })
  return problems
}
