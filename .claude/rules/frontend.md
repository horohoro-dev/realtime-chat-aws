---
paths:
  - "frontend/**"
---

# フロントエンドの UI の決まり

- UI は React Aria Components と Tailwind CSS で作る
- パッケージマネージャーは pnpm。npm と yarn のコマンドやロックファイルを使わない
- トースト通知（React Aria Components の `Toast` など）は使わない。結果はインラインの `Alert` かページ遷移で伝える
- React などの書き方は docs/development/frontend-rules.md に従う。とくに、Effect は外部のシステムとの同期にだけ使い、サーバーのデータは `src/api/queries/` の TanStack Query のフックで扱う
