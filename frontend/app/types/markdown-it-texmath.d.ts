declare module 'markdown-it-texmath' {
  import type { PluginWithOptions } from 'markdown-it'

  interface TexmathOptions {
    engine?: unknown
    delimiters?: string | string[]
    katexOptions?: Record<string, unknown>
    outerSpace?: boolean
  }

  const texmath: PluginWithOptions<TexmathOptions>
  export default texmath
}
