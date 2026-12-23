/** SC-007: el portafolio con 5,000 movimientos se muestra en menos de 3 segundos. scripts/test.sh los crea. */
import { expect, test } from '@playwright/test'
import { login } from './helpers'

const LIMIT = 3000

test('el portafolio con 5,000 movimientos aparece en menos de 3 segundos', async ({ page }) => {
  await login(page, 'volumen')
  const times: number[] = []
  for (let n = 0; n < 3; n++) {
    const start = Date.now()
    await page.goto('/')
    await expect(page.getByText('Valor total', { exact: true })).toBeVisible({ timeout: 10 * LIMIT })
    await expect(page.getByRole('rowheader', { name: /^V9 / }).first()).toBeVisible()
    times.push(Date.now() - start)
  }
  console.log(`Portafolio con 5,000 movimientos: ${times.join(', ')} ms`)
  // Todas las veces, no el promedio
  expect(Math.max(...times)).toBeLessThan(LIMIT)
})
