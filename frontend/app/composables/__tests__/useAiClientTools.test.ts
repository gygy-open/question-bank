import { describe, it, expect, vi, beforeEach } from 'vitest'

const navigateTo = vi.fn()
vi.stubGlobal('navigateTo', navigateTo)
vi.stubGlobal('useCookie', () => ({ value: 'token' }))
vi.stubGlobal('useNuxtApp', () => ({ runWithContext: (fn: () => unknown) => fn() }))
const teamsState = { value: [] as { id: number }[] }
vi.stubGlobal('useState', () => teamsState)

const { useAiClientTools } = await import('../useAiClientTools')

describe('useAiClientTools.open_composition', () => {
    beforeEach(() => navigateTo.mockReset())

    it('builds the URL from validated parts', async () => {
        const res = await useAiClientTools().run('open_composition', {
            composition_id: 42,
        })
        expect(res.ok).toBe(true)
        expect(navigateTo).toHaveBeenCalledWith('/compositions/42')
    })

    it('never navigates to a model-supplied path', async () => {
        // A prompt injection in an imported document must not become an open redirect.
        const res = await useAiClientTools().run('open_composition', {
            composition_id: '../../evil',
        })
        expect(res.ok).toBe(false)
        expect(navigateTo).not.toHaveBeenCalled()
    })

    it('rejects a non-integer id', async () => {
        const res = await useAiClientTools().run('open_composition', {
            composition_id: 1.5,
        })
        expect(res.ok).toBe(false)
        expect(navigateTo).not.toHaveBeenCalled()
    })

    it('rejects a non-positive id', async () => {
        const res = await useAiClientTools().run('open_composition', {
            composition_id: 0,
            scope: 'shared',
        })
        expect(res.ok).toBe(false)
        expect(navigateTo).not.toHaveBeenCalled()
    })

    it('reports unknown tools instead of throwing', async () => {
        const res = await useAiClientTools().run('rm_rf', {})
        expect(res.ok).toBe(false)
        expect(res.content).toContain('rm_rf')
    })
})

describe('useAiClientTools.open_page', () => {
    beforeEach(() => navigateTo.mockReset())

    it('navigates to the route for a known page key', async () => {
        const res = await useAiClientTools().run('open_page', { page: 'question_library' })
        expect(res.ok).toBe(true)
        expect(navigateTo).toHaveBeenCalledWith('/questions')
    })

    it('rejects an unknown page key', async () => {
        const res = await useAiClientTools().run('open_page', { page: 'users' })
        expect(res.ok).toBe(false)
        expect(navigateTo).not.toHaveBeenCalled()
    })

    it('never navigates to a model-supplied path', async () => {
        // A prompt injection in an imported document must not become an open redirect.
        const res = await useAiClientTools().run('open_page', { page: '/evil.test' })
        expect(res.ok).toBe(false)
        expect(navigateTo).not.toHaveBeenCalled()
    })

    it('opens the requested team page from a validated integer id', async () => {
        const res = await useAiClientTools().run('open_page', { page: 'compositions_team', team_id: 7 })
        expect(res.ok).toBe(true)
        expect(navigateTo).toHaveBeenCalledWith('/compositions/team/7')
    })

    it('falls back to the first team, then to my compositions', async () => {
        teamsState.value = [{ id: 3 }]
        await useAiClientTools().run('open_page', { page: 'compositions_team', team_id: '../x' })
        expect(navigateTo).toHaveBeenLastCalledWith('/compositions/team/3')
        teamsState.value = []
        await useAiClientTools().run('open_page', { page: 'compositions_team' })
        expect(navigateTo).toHaveBeenLastCalledWith('/compositions/me')
    })
})
