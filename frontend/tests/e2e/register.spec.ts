/** Recorrido 1 de quickstart.md: el caso de referencia, de principio a fin, en el navegador. */
import { readFile } from 'node:fs/promises'
import { expect, test } from '@playwright/test'
import { confirm, email, expectRow, field, fill, watchProblems } from './helpers'

const ETF = 'DEMO · SIC · ETF Demo'

test('registrar el portafolio, rechazar errores y corregir', async ({ page }) => {
  const problems = watchProblems(page)

  await page.goto('/movimientos')
  await expect(page).toHaveURL('/entrar')
  await field(page, 'Correo').fill(email('registro'))
  await field(page, 'Contraseña').fill('incorrecta')
  await page.getByRole('button', { name: 'Entrar' }).click()
  await expect(page.getByRole('alert')).toContainText('Correo o contraseña incorrectos')
  await field(page, 'Contraseña').fill(process.env.E2E_PASSWORD!)
  await page.getByRole('button', { name: 'Entrar' }).click()
  await expect(page.getByRole('heading', { name: 'Portafolio' })).toBeVisible()

  await page.getByRole('link', { name: 'Cuentas y ETF' }).click()
  await field(page, 'Nombre').fill('Bolsa demo')
  await field(page, /Últimos 4 dígitos/).fill('1234')
  await page.getByRole('button', { name: 'Agregar cuenta' }).click()
  await expect(page.getByText('Banamex ••••1234')).toBeVisible()
  await field(page, 'Nombre del ETF').fill('ETF Demo')
  await field(page, 'Clave').fill('demo')
  await page.getByRole('button', { name: 'Agregar ETF' }).click()
  await expect(page.getByText('DEMO · SIC · MXN')).toBeVisible()

  await page.getByRole('link', { name: 'Capturar', exact: true }).click()
  await fill(page, 'Saldo inicial', '2026-01-02', {
    'ETF (opcional)': ETF, 'Títulos que ya tienes': '10', 'Costo total (opcional)': '1,000',
    'Efectivo inicial (opcional)': '5,000',
  })
  await expectRow(page, 'Títulos de DEMO (SIC)', '0', '10')
  await expectRow(page, 'Efectivo MXN', '0.00 MXN', '5,000.00 MXN')
  await confirm(page)

  const purchase = { ETF, Títulos: '5', 'Precio por título (MXN)': '120', 'Comisión (opcional)': '1.50',
    'IVA (opcional)': '0.24' }
  await fill(page, 'Compra', '2026-01-05', purchase)
  await expectRow(page, 'Títulos de DEMO (SIC)', '10', '15')
  await expectRow(page, 'Costo de DEMO', '1,000.00 MXN', '1,601.74 MXN')
  await expectRow(page, 'Efectivo MXN', '5,000.00 MXN', '4,398.26 MXN')
  await confirm(page)

  // Repetir la compra avisa y no se puede confirmar sin aceptarlo
  await fill(page, 'Compra', '2026-01-05', purchase)
  await expect(page.getByText('Posible duplicado')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Confirmar' })).toBeDisabled()
  await page.getByRole('button', { name: 'Volver a editar' }).click()

  await fill(page, 'Venta', '2026-01-06', { ...purchase, Títulos: '3', 'Precio por título (MXN)': '130',
    'Comisión (opcional)': '1', 'IVA (opcional)': '0.16' })
  await expectRow(page, 'Costo de DEMO', '1,601.74 MXN', '1,281.39 MXN')
  await expectRow(page, 'Efectivo MXN', '4,398.26 MXN', '4,787.10 MXN')
  await confirm(page)

  await fill(page, 'Dividendo', '2026-01-07', { ETF, 'Dividendo bruto': '20', 'Retención (opcional)': '2' })
  await expectRow(page, 'Efectivo MXN', '4,787.10 MXN', '4,805.10 MXN')
  await confirm(page)

  await fill(page, 'Split', '2026-01-08', { ETF, 'Por cada… títulos': '1', 'Recibes… títulos': '2' })
  await expectRow(page, 'Títulos de DEMO (SIC)', '12', '24')
  await confirm(page)

  await fill(page, 'Depósito', '2026-01-09', { Importe: '1000' })
  await expectRow(page, 'Efectivo MXN', '4,805.10 MXN', '5,805.10 MXN')
  await confirm(page)

  await fill(page, 'Venta', '2026-01-10', { ETF, Títulos: '25', 'Precio por título (MXN)': '60' })
  await expect(page.getByRole('alert')).toContainText('hay 24 títulos de DEMO y la venta requiere 25')

  await page.getByRole('link', { name: 'Portafolio' }).click()
  await expectRow(page, 'DEMO SIC ETF Demo', 'Bolsa demo', '24', '—', '—', '1,281.39 MXN', /^— ?—$/, '68.49 MXN')
  await expectRow(page, 'Bolsa demo', '5,805.10 MXN', '5,805.10 MXN', '5,805.10 MXN')
  await expect(page.getByText('Precio de DEMO (SIC)')).toBeVisible()

  // La corrección conserva el original, lo cancela y registra el nuevo
  await page.getByRole('link', { name: 'Movimientos' }).click()
  await page.getByRole('row', { name: /Depósito/ }).getByRole('button', { name: 'Corregir' }).click()
  await expect(field(page, 'Importe')).toHaveValue('1000')
  await field(page, 'Motivo de la corrección').fill('Eran 1,500')
  await field(page, 'Importe').fill('1500')
  await page.getByRole('button', { name: 'Ver efecto' }).click()
  await expectRow(page, 'Efectivo MXN', '5,805.10 MXN', '6,305.10 MXN')
  await page.getByRole('button', { name: 'Confirmar' }).click()
  await expect(page).toHaveURL('/movimientos')
  await expect(page.getByRole('row', { name: /Depósito Cancelado/ })).toHaveCount(1)
  await expect(page.getByRole('row', { name: /Depósito Corrección/ })).toHaveCount(1)
  await expect(page.getByRole('row', { name: /Reversa/ })).toHaveCount(1)

  await field(page, 'Tipo').selectOption({ label: 'Compra' })
  await expect(page.getByRole('row')).toHaveCount(2)
  const download = page.waitForEvent('download')
  await page.getByRole('link', { name: /Exportar/ }).click()
  const csv = await readFile(await (await download).path(), 'utf8')
  expect(csv).toContain('-600')
  expect(csv).not.toContain('DEPOSIT')

  await page.getByRole('button', { name: 'Cerrar sesión' }).click()
  await expect(page).toHaveURL('/entrar')
  await page.goto('/')
  await expect(page).toHaveURL('/entrar')
  expect(problems).toEqual([])
})
