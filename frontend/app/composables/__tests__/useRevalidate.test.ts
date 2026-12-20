import { afterEach, describe, expect, it, vi } from 'vitest'
import * as Vue from 'vue'
import { createApp, defineComponent, h, KeepAlive, nextTick, ref, shallowRef, Suspense, type App } from 'vue'
import { useRevalidate } from '@/composables/useRevalidate'

let app: App | null = null

afterEach(() => {
  app?.unmount()
  app = null
  vi.useRealTimers()
})

const flush = () => new Promise(r => setTimeout(r, 0))
// Internal helper that <script setup> compiles `await` to; exported at runtime but hidden from vue's types.
const withAsyncContext = (Vue as unknown as {
  withAsyncContext: (getAwaitable: () => Promise<unknown>) => [Promise<unknown>, () => void]
}).withAsyncContext

// Same nesting as NuxtPage: KeepAlive > route wrapper > Suspense > page.
function mountKeptAlive({ asyncSetup = false } = {}) {
  const status = ref('success')
  const refresh = vi.fn(async () => {
    status.value = 'pending'
    await Promise.resolve()
    status.value = 'success'
  })
  const Page = defineComponent({
    async setup() {
      // Pages call useRevalidate after `await useAPI(...)`; this is what <script setup> compiles an await to.
      if (asyncSetup) {
        const [pending, restore] = withAsyncContext(flush)
        await pending
        restore()
      }
      useRevalidate(refresh, status)
      return () => h('div')
    },
  })
  const PageRoute = defineComponent({ render: () => h(Suspense, null, { default: () => h(Page) }) })
  const Other = defineComponent({ render: () => h('div') })
  const current = shallowRef<unknown>(PageRoute)
  app = createApp({ render: () => h(KeepAlive, null, [h(current.value as never)]) })
  app.mount(document.createElement('div'))
  return {
    refresh,
    leave: async () => { current.value = Other; await flush(); await nextTick() },
    back: async () => { current.value = PageRoute; await flush(); await nextTick() },
  }
}

describe('useRevalidate', () => {
  it.each([false, true])('首次挂载不重复请求，回到被缓存的页面时重新请求（async setup: %s）', async (asyncSetup) => {
    const { refresh, leave, back } = mountKeptAlive({ asyncSetup })
    await flush()
    await nextTick()
    expect(refresh).not.toHaveBeenCalled()

    await leave()
    await back()
    expect(refresh).toHaveBeenCalledTimes(1)
  })

  it('窗口切回时只刷新一次，页面不在前台时不刷新', async () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(0)
    const { refresh, leave } = mountKeptAlive()
    await flush()
    vi.setSystemTime(60_000)

    document.dispatchEvent(new Event('visibilitychange'))
    window.dispatchEvent(new Event('focus'))
    await flush()
    expect(refresh).toHaveBeenCalledTimes(1)

    await leave()
    vi.setSystemTime(120_000)
    window.dispatchEvent(new Event('focus'))
    expect(refresh).toHaveBeenCalledTimes(1)
  })
})
