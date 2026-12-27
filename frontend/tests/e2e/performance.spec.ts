/** SC-007 de 001 y SC-010 de 002: el portafolio con 5,000 movimientos y 100 contratos se muestra en menos de 3 segundos.
 * SC-010 de 003: también la lista de órdenes y una propuesta, con 500 órdenes. scripts/test.sh los crea. */
import { expect, test } from '@playwright/test'
import { login } from './helpers'

const LIMIT = 3000

test('el portafolio con 5,000 movimientos y 100 contratos aparece en menos de 3 segundos', async ({ page }) => {
  await login(page, 'volumen')
  const times: number[] = []
  for (let n = 0; n < 3; n++) {
    const start = Date.now()
    await page.goto('/')
    await expect(page.getByText('Valor total', { exact: true })).toBeVisible({ timeout: 10 * LIMIT })
    await expect(page.getByRole('rowheader', { name: /^V9 / }).first()).toBeVisible()
    await expect(page.getByRole('rowheader', { name: /^CEDE 49/ })).toBeVisible()
    // Llega en otra consulta
    await expect(page.getByText('Pagos vencidos sin registrar')).toBeVisible()
    times.push(Date.now() - start)
  }
  console.log(`Portafolio con 5,000 movimientos y 100 contratos: ${times.join(', ')} ms`)
  // Todas las veces, no el promedio
  expect(Math.max(...times)).toBeLessThan(LIMIT)
})

test('las órdenes y una propuesta con 5,000 movimientos y 500 órdenes aparecen en menos de 3 segundos', async ({ page }) => {
  await login(page, 'volumen')
  const lists: number[] = []
  const proposals: number[] = []
  for (let n = 0; n < 3; n++) {
    let start = Date.now()
    await page.goto('/ordenes')
    await expect(page.getByRole('article')).toHaveCount(50, { timeout: 10 * LIMIT })
    lists.push(Date.now() - start)
    start = Date.now()
    await page.getByRole('button', { name: 'Calcular propuesta' }).click()
    await expect(page.getByText('Sobrante:')).toBeVisible({ timeout: 10 * LIMIT })
    proposals.push(Date.now() - start)
  }
  console.log(`Con 500 órdenes: lista ${lists.join(', ')} ms; propuesta ${proposals.join(', ')} ms`)
  expect(Math.max(...lists, ...proposals)).toBeLessThan(LIMIT)
})
