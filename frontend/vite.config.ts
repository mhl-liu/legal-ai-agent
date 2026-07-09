import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { resolve } from 'path'

export default defineConfig({
  plugins: [vue()],

  resolve: {
    // @ 符号代表 src 目录，方便导入
    // 比如 import xxx from '@/services/api' 等于 import xxx from './src/services/api'
    alias: {
      '@': resolve(__dirname, 'src'),
    },
  },

  server: {
    port: 3000,  // 前端开发服务器跑在 3000 端口

    // 代理配置：把 /api 和 /ws 请求转发到后端
    proxy: {
      '/api': {
        target: 'http://localhost:8000',  // 后端地址
        changeOrigin: true,
      },
      '/ws': {
        target: 'ws://localhost:8000',    // WebSocket 后端地址
        ws: true,                         // 启用 WebSocket 代理
      },
    },
  },
})

