import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
export default defineConfig({ plugins: [vue()], base: '/app/', build: { outDir: '../public/app', emptyOutDir: true }, server: { port: 5173, proxy: { '/api': 'http://127.0.0.1:8080' } } })
