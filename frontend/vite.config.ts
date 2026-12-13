import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// 生产构建产物由 FastAPI 直接托管在 /，与接口同源；
// 本地联调时用 VITE_API_BASE 指向后端地址，不在仓库里写死任何主机名。
export default defineConfig({
  plugins: [react()],
  build: { outDir: "dist", emptyOutDir: true },
});
