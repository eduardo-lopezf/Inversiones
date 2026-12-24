/** Recorrido 1 de specs/002-renta-fija-bim/quickstart.md: el PRLV y el CEDE de referencia en el navegador. */
import { expect, test } from '@playwright/test'
import { conditions, confirm, expectRow, field, fill, login, paid, watchProblems } from './helpers'
import { day } from '../../src/format'

test('registrar un PRLV y un CEDE con sus pagos, y corregirlos', async ({ page }) => {
  const problems = watchProblems(page)
  await login(page, 'contratos')
  await page.getByRole('link', { name: 'Cuentas y ETF' }).click()
  await field(page, 'Institución').selectOption('BIM')
  await field(page, 'Nombre').fill('BIM demo')
  await field(page, /Últimos 4 dígitos/).fill('5678')
  await page.getByRole('button', { name: 'Agregar cuenta' }).click()
  await expect(page.getByText('BIM ••••5678')).toBeVisible()

  await page.getByRole('link', { name: 'Capturar', exact: true }).click()
  await fill(page, 'Depósito', '2026-01-15', { Importe: '250000' })
  await confirm(page)

  await page.getByRole('link', { name: 'Contratos' }).click()
  await conditions(page, {
    Producto: 'PRLV', 'Nombre del contrato': 'PRLV enero', 'Capital (MXN)': '100,000', 'Tasa anual bruta (%)': '10',
    'Fecha de inicio': '2026-01-15', 'Fecha de vencimiento': '2026-04-16',
  })
  // Llega estimado, pero sin marcar
  await expect(paid(page, '2026-04-16')).not.toBeChecked()
  await expect(field(page, `Interés bruto del ${day('2026-04-16')}`)).toHaveValue('2527.78')
  await expect(field(page, `Retención del ${day('2026-04-16')}`)).toHaveValue('224.38')
  await paid(page, '2026-04-16').check()
  await page.getByRole('button', { name: 'Ver efecto' }).click()
  await expectRow(page, 'Capital de PRLV enero', '0.00 MXN', '0.00 MXN')
  await expectRow(page, 'Efectivo MXN', '250,000.00 MXN', '252,303.40 MXN')
  await confirm(page)

  const cede = {
    Producto: 'CEDE', 'Nombre del contrato': 'CEDE enero', 'Capital (MXN)': '120000', 'Tasa anual bruta (%)': '8',
    'Fecha de inicio': '2026-01-15', 'Fecha de vencimiento': '2027-01-15',
  }
  await conditions(page, cede)
  await paid(page, '2026-02-15').check()
  await field(page, `Interés bruto del ${day('2026-02-15')}`).fill('930')
  await expect(page.getByText(/Diferencia: 103\.33/)).toBeVisible()
  // Corregir la tasa recalcula lo demás y conserva lo marcado
  await field(page, 'Tasa anual bruta (%)').fill('9')
  await page.getByRole('button', { name: 'Calcular pagos' }).click()
  await expect(paid(page, '2026-02-15')).toBeChecked()
  await expect(page.getByText(/Diferencia:/)).toHaveCount(0)
  await expect(field(page, `Interés bruto del ${day('2026-03-15')}`)).toHaveValue('840')
  await paid(page, '2026-03-15').check()
  await paid(page, '2026-04-15').check()
  await page.getByRole('button', { name: 'Ver efecto' }).click()
  await expectRow(page, 'Capital de CEDE enero', '0.00 MXN', '120,000.00 MXN')
  await expectRow(page, 'Efectivo MXN', '252,303.40 MXN', '134,737.09 MXN')
  await confirm(page)
  await expect(page.getByRole('heading', { name: 'CEDE enero' })).toBeVisible()

  // Un pago posterior, con un importe distinto al estimado
  await page.getByRole('button', { name: `Registrar el pago del ${day('2026-05-15')}` }).click()
  await expect(field(page, 'Interés bruto')).toHaveValue('900')
  await field(page, 'Interés bruto').fill('901')
  await expect(page.getByText(/Diferencia contra lo estimado: 1\.00/)).toBeVisible()
  await page.getByRole('button', { name: 'Ver efecto' }).click()
  await confirm(page)
  await expect(page.getByRole('row', { name: /Diferencia: 1\.00/ })).toHaveCount(1)

  // Corregir condiciones no cambia los pagos
  await page.getByRole('button', { name: 'Corregir condiciones' }).click()
  await field(page, 'Motivo de la corrección').fill('Nombre equivocado')
  await field(page, 'Nombre del contrato').fill('CEDE anual')
  await page.getByRole('button', { name: 'Ver efecto' }).click()
  await page.getByRole('button', { name: 'Confirmar' }).click()
  await expect(page.getByRole('status')).toContainText('Condiciones corregidas')

  // Corregir un pago desde Movimientos conserva el original
  await page.getByRole('link', { name: 'Ver sus movimientos' }).click()
  await page.getByRole('row', { name: /Interés/ }).first().getByRole('button', { name: 'Corregir' }).click()
  await expect(field(page, 'Interés bruto')).toHaveValue('901')
  await expect(field(page, 'Tipo de movimiento').getByRole('option')).toHaveText(['Interés', 'Devolución de capital'])
  await field(page, 'Motivo de la corrección').fill('Eran 900')
  await field(page, 'Interés bruto').fill('900')
  await page.getByRole('button', { name: 'Ver efecto' }).click()
  await page.getByRole('button', { name: 'Confirmar' }).click()
  await expect(page).toHaveURL('/movimientos')
  await expect(page.getByRole('row', { name: /Interés Cancelado/ })).toHaveCount(1)
  await page.getByRole('link', { name: 'Contratos' }).click()
  await page.getByRole('button', { name: 'CEDE anual' }).click()
  await expect(page.getByText(/Diferencia:/)).toHaveCount(0)
  expect(problems).toEqual([])
})
