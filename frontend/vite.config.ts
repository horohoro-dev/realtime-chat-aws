/// <reference types="vitest/config" />
import babel from "@rolldown/plugin-babel";
import tailwindcss from "@tailwindcss/vite";
import react, { reactCompilerPreset } from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ mode }) => {
  // maintenance.html に出す、環境を動かす時間帯（例：「毎日 12:00〜翌 3:00」）。
  // デプロイのワークフローが環境ごとに渡す。環境変数にも .env のファイルにもないビルド（ローカル、CI）では時刻を出さない。
  // Vite は HTML の %VITE_SERVICE_HOURS% を置き換えるとき、.env のファイルの値より process.env の値を使う
  const env = loadEnv(mode, process.cwd(), "VITE_");
  process.env.VITE_SERVICE_HOURS = env.VITE_SERVICE_HOURS || "決めた時間帯";

  return {
    // React Compiler がコンポーネントとフックのメモ化をビルド時に入れる（docs/development/frontend-rules.md の4章）
    plugins: [react(), babel({ presets: [reactCompilerPreset()] }), tailwindcss()],
    build: {
      rolldownOptions: {
        // maintenance.html は、stg と prd で API が止まっているときに CloudFront が返すページ
        input: { index: "index.html", maintenance: "maintenance.html" },
      },
    },
    // preview.proxy の既定値は server.proxy なので、vite preview も同じように転送する
    server: {
      // stg と prd と同じく、画面と API を同じオリジンから配信してセッション Cookie と CSRF トークンを使う
      proxy: {
        "/api": {
          target: process.env.API_PROXY_TARGET ?? "http://localhost:8000",
          // Host を画面のオリジンのままにする。Django の CSRF の検査は Origin と Host が同じかを見る
          changeOrigin: false,
        },
        "/ws": {
          target: process.env.API_PROXY_TARGET ?? "http://localhost:8000",
          ws: true,
          // Django Channels の OriginValidator は、ブラウザが送った Origin（画面のオリジン）を見る
          changeOrigin: false,
        },
      },
    },
    test: {
      environment: "jsdom",
      setupFiles: ["./src/test/setup.ts"],
      // e2e/ は Playwright のテスト
      include: ["src/**/*.test.{ts,tsx}"],
      // 日時の表示はブラウザのタイムゾーンで決まるので、テストは UTC にそろえる
      env: { TZ: "UTC" },
    },
  };
});
