// Remember where the user came from so the settings center's back button returns there.
export default defineNuxtRouteMiddleware((to, from) => {
  if (to.path.startsWith('/settings') && from && !from.path.startsWith('/settings') && from.matched.length) {
    useState('settings-return-to', () => '/').value = from.fullPath
  }
})
