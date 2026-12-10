import { defineConfig } from 'vitest/config'
import { fileURLToPath } from 'node:url'

// Node 25+ 内置的 Web Storage 会在全局定义一个值为 undefined 的 localStorage，
// 遮住 happy-dom 注入的实现；在支持该开关的 Node 上关闭它。
const execArgv = process.allowedNodeEnvironmentFlags.has('--no-experimental-webstorage')
    ? ['--no-experimental-webstorage']
    : []

export default defineConfig({
    test: {
        environment: 'happy-dom',
        include: ['app/**/*.{test,spec}.ts', 'scripts/**/*.{test,spec}.ts'],
        poolOptions: {
            forks: { execArgv },
            threads: { execArgv },
        },
    },
    resolve: {
        alias: {
            '@': fileURLToPath(new URL('./app', import.meta.url)),
        },
    },
})
