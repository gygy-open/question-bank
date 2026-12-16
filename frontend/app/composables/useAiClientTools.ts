// Tools the model can ask the browser to execute.
//
// The channel is: backend emits an SSE `client_tool` frame and parks the still-open
// stream on a ticket; we run the handler here and POST the result back, which wakes
// the generator. Because Nuxt runs as an SPA and the chat stream has no AbortController,
// a route change does NOT interrupt the stream — so "navigate, then report back"
// works inside a single request.
//
// SECURITY: handlers take structured arguments only. Never accept a raw URL or path
// from the model — imported documents are fed to it, so a prompt injection would turn
// a path-taking navigation tool into an open redirect.

interface ClientToolResult {
    ok: boolean
    content?: string
    data?: Record<string, unknown>
}

type ClientToolHandler = (args: Record<string, any>) => Promise<ClientToolResult>

// Keys must match PAGE_KEYS in backend/app/ai/tools/client.py exactly.
const PAGE_ROUTES: Record<string, string> = {
    question_library: '/questions',
    knowledge_points: '/knowledge-points',
    subjects: '/settings/subjects',
    tags: '/tags',
    compositions_me: '/compositions/me',
    // Resolved per call (needs a team id); see open_page.
    compositions_team: '/compositions/me',
    compositions_shared_with_me: '/compositions/shared-with-me',
    import_review: '/imports',
    dashboard: '/',
}

// Always available: navigation works from anywhere.
const builtins: Record<string, ClientToolHandler> = {
    async open_composition(args) {
        const id = Number(args?.composition_id)
        if (!Number.isInteger(id) || id <= 0) {
            return { ok: false, content: 'composition_id 不是有效的稿件 id。' }
        }
        // URL is built here from validated parts; the model never supplies a path.
        await navigateTo(`/compositions/${id}`)
        return { ok: true, content: '已在浏览器中打开该稿件。', data: { composition_id: id } }
    },

    async open_page(args) {
        const page = String(args?.page ?? '')
        let path = PAGE_ROUTES[page]
        if (!path) {
            return { ok: false, content: `未知的页面标识：${page}` }
        }
        if (page === 'compositions_team') {
            // Read synchronously, before any await, while the Nuxt context is still available.
            const requested = Number(args?.team_id)
            const teamId = Number.isInteger(requested) && requested > 0
                ? requested
                : useState<{ id: number }[]>('teams-list', () => []).value[0]?.id
            if (teamId) path = `/compositions/team/${teamId}`
        }
        await navigateTo(path)
        return { ok: true, content: '已在浏览器中打开该页面。', data: { page } }
    },
}

// Page-scoped tools, registered while the owning page is active. Module-scoped so the
// chat stream (which lives outside any component) can reach them.
//
// Tools that act on a specific page's live state MUST be registered/unregistered on
// activate/deactivate rather than mount/unmount: app.vue uses a global
// <NuxtPage keepalive />, so a page that the user navigated away from is still mounted
// and would otherwise keep answering — editing a canvas nobody is looking at.
const registered = new Map<string, ClientToolHandler>()

export function registerClientTool(name: string, handler: ClientToolHandler): void {
    registered.set(name, handler)
}

export function unregisterClientTool(name: string): void {
    registered.delete(name)
}

export function useAiClientTools() {
    const run = async (name: string, args: Record<string, any>): Promise<ClientToolResult> => {
        const handler = builtins[name] ?? registered.get(name)
        // Not registered is a normal outcome, not a bug: the user may have navigated away
        // mid-run. Fail fast with a readable message instead of letting the run hang.
        if (!handler) return { ok: false, content: `前端没有实现工具 ${name}。` }
        try {
            return await handler(args ?? {})
        } catch (e: any) {
            return { ok: false, content: `前端执行失败：${e?.message ?? e}` }
        }
    }

    /** Execute the requested tool and report the outcome back to the parked run. */
    const handleRequest = async (payload: {
        run_id: string
        ticket: string
        tool: string
        input?: Record<string, any>
    }) => {
        // Captured before navigating: a route change crosses an await, and Nuxt's
        // composable context does not survive that, so useCookie() must run wrapped
        // in this reference rather than being called fresh afterwards.
        const nuxtApp = useNuxtApp()
        const result = await run(payload.tool, payload.input ?? {})
        const token = nuxtApp.runWithContext(() => useCookie('token').value)
        try {
            await $fetch(`/api/v1/chat/runs/${payload.run_id}/client-tool-result`, {
                method: 'POST',
                headers: token ? { Authorization: `Bearer ${token}` } : undefined,
                body: { ticket: payload.ticket, ...result },
            })
        } catch (e) {
            // The run will fall back to its own timeout; nothing useful to do here.
            console.error('Failed to report client tool result', e)
        }
    }

    return { run, handleRequest }
}
