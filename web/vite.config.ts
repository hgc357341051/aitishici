import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// 版本唯一来源 package/manifest；构建时读取注入，关于页不写死（SPEC §15.4 / Q5）。
// 不依赖 import.meta.url / __dirname：Vite 会把 config bundle 到临时文件，
// 相对路径会漂；process.cwd() 在 npm run dev / build 下稳定指向 web/，另留根目录兜底。
function manifestVersion(): string {
  const candidates = [
    join(process.cwd(), '..', 'package', 'manifest'),
    join(process.cwd(), 'package', 'manifest'),
  ]
  for (const file of candidates) {
    try {
      const match = readFileSync(file, 'utf8').match(/^version\s*=\s*(.+)$/m)
      if (match) return match[1].trim()
    } catch { /* 尝试下一个候选路径 */ }
  }
  return '—'
}

// 网关前缀：fnOS 统一网关把 /app/prompt-enhancer 转发到本应用。
// 本地 dev 走 proxy：/app/prompt-enhancer/api/** -> localhost:8080/api/**。
export default defineConfig({
  base: '/app/prompt-enhancer/',
  define: { __APP_VERSION__: JSON.stringify(manifestVersion()) },
  plugins: [vue()],
  server: {
    port: 5173,
    proxy: {
      '/app/prompt-enhancer/api': {
        target: 'http://localhost:8080',
        changeOrigin: true,
        rewrite: (path: string) => path.replace(/^\/app\/prompt-enhancer/, ''),
      },
    },
  },
  build: {
    target: 'es2020',
    cssCodeSplit: true,
  },
})
