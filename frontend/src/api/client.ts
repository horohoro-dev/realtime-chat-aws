import createClient, { type Middleware } from "openapi-fetch";
import type { paths } from "./schema.d.ts";

const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS", "TRACE"]);

function readCookie(name: string): string | undefined {
  const prefix = `${name}=`;
  const entry = document.cookie
    .split(";")
    .map((part) => part.trim())
    .find((part) => part.startsWith(prefix));
  return entry === undefined ? undefined : decodeURIComponent(entry.slice(prefix.length));
}

// Django の CSRF の検査は、Cookie の csrftoken と同じ値を X-CSRFToken ヘッダーで送ることを求める
export const csrfMiddleware: Middleware = {
  onRequest({ request }) {
    if (SAFE_METHODS.has(request.method)) {
      return undefined;
    }
    const token = readCookie("csrftoken");
    if (token === undefined || token === "") {
      return undefined;
    }
    request.headers.set("X-CSRFToken", token);
    return request;
  },
};

// frontend/public/maintenance.html。stg と prd では、API が止まっているとき CloudFront がこのページを返す
export const MAINTENANCE_PAGE_PATH = "/maintenance.html";
const MAINTENANCE_STATUSES = new Set([502, 503, 504]);

// API は JSON を返すので、502、503、504 で HTML が返ったら、API の前の CloudFront か ALB が返したページとみなす
export function createMaintenanceMiddleware(navigate: (url: string) => void): Middleware {
  return {
    onResponse({ response }) {
      const contentType = response.headers.get("Content-Type") ?? "";
      if (MAINTENANCE_STATUSES.has(response.status) && contentType.startsWith("text/html")) {
        navigate(MAINTENANCE_PAGE_PATH);
      }
      return undefined;
    },
  };
}

export function createApiClient<Paths extends object>(
  navigate: (url: string) => void = (url) => window.location.assign(url),
) {
  const apiClient = createClient<Paths>({
    baseUrl: window.location.origin,
    // openapi-fetch は既定では createClient の時点の globalThis.fetch を持ち続ける。
    // 呼ぶたびに参照して、MSW などがあとから差し替えた fetch も使う
    fetch: (request) => globalThis.fetch(request),
  });
  apiClient.use(csrfMiddleware, createMaintenanceMiddleware(navigate));
  return apiClient;
}

export const client = createApiClient<paths>();
