import { createApp, watch } from 'vue'
import { signedIn } from './api/client'
import App from './App.vue'
import { router } from './router'
import './styles.css'

watch(signedIn, (now, before) => {
  if (before && !now) router.push('/entrar')
})
createApp(App).use(router).mount('#app')
