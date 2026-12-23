import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: 'tests/e2e',
  outputDir: 'test-results',
  forbidOnly: true,
  // Cada recorrido usa su propio espacio de trabajo
  workers: 2,
  use: {
    baseURL: process.env.E2E_BASE_URL ?? 'http://127.0.0.1:8421',
    // Usa el Google Chrome instalado, sin descargar otro navegador
    channel: 'chrome',
    locale: 'es-MX',
    trace: 'retain-on-failure',
  },
})
