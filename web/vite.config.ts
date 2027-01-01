import { defineConfig } from "vite"
import vue from "@vitejs/plugin-vue"
export default defineConfig({
 base: "./",
 plugins:[vue()],
 build:{target:"chrome115",assetsInlineLimit:2048,chunkSizeWarningLimit:850},
})