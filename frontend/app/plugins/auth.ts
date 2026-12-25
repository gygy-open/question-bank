import { isCapturePath } from '@/lib/submissions'

export default defineNuxtPlugin(async () => {
  const route = useRoute()

  // /capture 只用收卷凭证，不需要当前用户
  if (route.path === '/test' || isCapturePath(route.path)) {
    return
  }

  const { fetchUser, user, token } = useAuth()

  if (token.value && !user.value) {
    await fetchUser()
  }
})
