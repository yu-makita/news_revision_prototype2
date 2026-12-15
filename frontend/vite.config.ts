import {SERVICE_NAME,SERVICE_DESCRIPTION} from './src/brand';
import {defineConfig} from 'vite';
import react from '@vitejs/plugin-react';
import {VitePWA} from 'vite-plugin-pwa';

export default defineConfig({
  // No custom environment variables are injected into the browser, including VITE_*.
  envPrefix:[],
  plugins:[react(),VitePWA({
    registerType:'prompt',injectRegister:false,
    manifest:{name:SERVICE_NAME,short_name:SERVICE_NAME,description:SERVICE_DESCRIPTION,lang:'ja',
      start_url:'/',scope:'/',display:'standalone',background_color:'#f7f8fa',theme_color:'#f7f8fa',
      icons:[{src:'/icon-192.png',sizes:'192x192',type:'image/png',purpose:'any maskable'},
             {src:'/icon-512.png',sizes:'512x512',type:'image/png',purpose:'any maskable'}]},
    workbox:{globPatterns:['**/*.{js,css,html,svg,png,woff2}'],navigateFallback:'index.html',
      navigateFallbackDenylist:[/^\/api(?:\/|$)/],cleanupOutdatedCaches:true,
      runtimeCaching:[{urlPattern:({url})=>url.pathname.startsWith('/api/'),handler:'NetworkOnly',method:'GET'}]},
    devOptions:{enabled:false}
  })],
  server:{port:5173,strictPort:true,proxy:{'/api':{target:process.env.AVATAR_API_PROXY||'http://127.0.0.1:8000',changeOrigin:false}}},
  build:{sourcemap:false}
});
