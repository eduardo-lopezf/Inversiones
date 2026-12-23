/** Recorrido 4 de quickstart.md: dar acceso a Claude, comprobar que solo consulta y quitárselo. */
import { expect, request, test } from '@playwright/test'
import { field, login, watchProblems } from './helpers'

test('crear un token de solo lectura, ver su actividad y revocarlo', async ({ page, baseURL }) => {
  const problems = watchProblems(page)
  await login(page, 'tokens')
  await page.getByRole('link', { name: 'Configuración' }).click()
  await expect(page.getByText('Claude todavía no tiene acceso.')).toBeVisible()
  await field(page, 'Nombre').fill('Claude de prueba')
  await page.getByRole('button', { name: 'Crear token' }).click()
  const token = await field(page, 'Token').inputValue()
  expect(token).toMatch(/^inv_/)
  const row = page.getByRole('row').filter({ has: page.getByRole('rowheader', { name: 'Claude de prueba' }) })
  await expect(row).toContainText('Activo')
  await expect(row).toContainText('Nunca')

  // Como lo usa el MCP: solo el token, sin cookie
  const claude = await request.newContext({ baseURL, extraHTTPHeaders: { Authorization: `Bearer ${token}` } })
  expect((await claude.get('/api/v1/portfolio')).status()).toBe(200)
  expect((await claude.post('/api/v1/accounts', { data: { institution_code: 'BANAMEX', alias: 'No' } })).status()).toBe(403)

  await page.reload()
  await expect(page.getByRole('heading', { name: 'Actividad reciente' })).toBeVisible()
  await expect(page.getByText(token)).toHaveCount(0)
  await expect(field(page, 'Token')).toHaveCount(0)
  await expect(row).not.toContainText('Nunca')
  const activity = page.getByRole('row').filter({ hasText: 'Token Claude de prueba' })
  await expect(activity.filter({ hasText: 'Consultó el portafolio' })).toContainText('Correcto')
  await expect(activity.filter({ hasText: 'Intentó una operación no permitida' })).toContainText('Rechazado')

  await row.getByRole('button', { name: 'Revocar' }).click()
  await row.getByRole('button', { name: 'Sí, revocar' }).click()
  await expect(row).toContainText('Revocado')
  expect((await claude.get('/api/v1/portfolio')).status()).toBe(401)
  await claude.dispose()

  await page.setViewportSize({ width: 375, height: 812 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)
  expect(problems).toEqual([])
})
