import { createRouter, createWebHistory } from 'vue-router'
import { api, signedIn } from './api/client'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', component: () => import('./views/PortfolioView.vue') },
    { path: '/contratos', component: () => import('./views/ContractsView.vue') },
    { path: '/intereses', component: () => import('./views/InterestView.vue') },
    { path: '/capturar', component: () => import('./views/CaptureView.vue') },
    { path: '/ordenes', component: () => import('./views/OrdersView.vue') },
    { path: '/reglas', component: () => import('./views/RulesView.vue') },
    { path: '/movimientos', component: () => import('./views/TransactionsView.vue') },
    { path: '/conciliar', component: () => import('./views/ReconciliationView.vue') },
    { path: '/catalogo', component: () => import('./views/CatalogView.vue') },
    { path: '/configuracion', component: () => import('./views/SettingsView.vue') },
    { path: '/entrar', component: () => import('./views/LoginView.vue') },
    { path: '/:rest(.*)*', redirect: '/' },
  ],
})

router.beforeEach(async (to) => {
  // La cookie no es visible para JavaScript: se pregunta a la API una sola vez
  if (signedIn.value === null) await api('GET', '/accounts').catch(() => (signedIn.value ??= false))
  if (!signedIn.value && to.path !== '/entrar') return '/entrar'
  if (signedIn.value && to.path === '/entrar') return '/'
})
