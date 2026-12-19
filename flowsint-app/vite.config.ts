import { tanstackRouter } from '@tanstack/router-plugin/vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig, loadEnv } from 'vite'
import { resolve } from 'path'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  // Osiris: dietro un inoltro di porta (Codespaces) il browser non raggiunge
  // l'API direttamente. Lì VITE_API_URL resta vuoto, così il client chiama
  // /api sulla stessa origine, e il proxy punta al servizio interno.
  const apiUrl = env.API_PROXY_TARGET || env.VITE_API_URL
  const allowedHosts = env.DEV_ALLOWED_HOSTS
    ? env.DEV_ALLOWED_HOSTS.split(',').map((h) => h.trim())
    : undefined

  return {
    plugins: [
      tailwindcss(),
      {
        ...tanstackRouter({
          target: 'react',
          routesDirectory: 'src/routes',
          generatedRouteTree: 'src/routeTree.gen.ts',
          // routeFileIgnorePrefix: '_',
          autoCodeSplitting: true,
          verboseFileRoutes: false,
          quoteStyle: 'double',
          semicolons: true
        }),
        enforce: 'pre'
      },
      react({
        babel: {
          plugins: ['babel-plugin-react-compiler']
        }
      })
    ],
    resolve: {
      alias: {
        '@': resolve(__dirname, 'src')
      }
    },
    server: {
      open: true,
      allowedHosts,
      proxy: {
        '/api': {
          target: apiUrl,
          changeOrigin: true,
          secure: false
        }
      }
    },
    preview: {
      open: false,
      host: '0.0.0.0',
      port: 5173
    },
    build: {
      rollupOptions: {
        output: {
          manualChunks: {
            'vendor-react': ['react', 'react-dom', 'react-dom/client'],
            'vendor-xyflow': ['@xyflow/react', '@xyflow/system'],
            'vendor-pixi': ['pixi.js'],
            'vendor-monaco': ['@monaco-editor/react'],
            'vendor-tiptap': ['@tiptap/react', '@tiptap/starter-kit', '@tiptap/core'],
            'vendor-map': ['maplibre-gl'],
            'vendor-charts': ['recharts', 'd3', 'd3-force'],
            'vendor-motion': ['framer-motion']
          }
        }
      }
    }
  }
})
