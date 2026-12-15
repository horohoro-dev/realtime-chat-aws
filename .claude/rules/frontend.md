---
paths:
  - "frontend/**"
---

# フロントエンドのUIの決まり

- UIはReact Aria ComponentsとTailwind CSSで作る
- パッケージマネージャーはpnpm。npmとyarnのコマンドやロックファイルを使わない
- トースト通知（React Aria Componentsの`Toast`など）は使わない。結果はインラインの`Alert`かページ遷移で伝える
- Reactなどの書き方はdocs/development/frontend-rules.mdに従う。とくにEffectは外部のシステムとの同期にだけ使い、サーバーのデータは`src/api/queries/`のTanStack Queryのフックで扱う
