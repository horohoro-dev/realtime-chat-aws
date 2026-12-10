import { useSyncExternalStore } from "react";

// 添付の id ごとの、S3 へのアップロードの進み具合（0 から 1）。
// この画面で送った添付だけが入り、完了の API を呼び終えたら消す
const store: {
  progress: ReadonlyMap<string, number>;
  listeners: ReadonlySet<() => void>;
} = { progress: new Map(), listeners: new Set() };

function notify() {
  store.listeners.forEach((listener) => {
    listener();
  });
}

function subscribe(listener: () => void) {
  store.listeners = new Set([...store.listeners, listener]);
  return () => {
    store.listeners = new Set([...store.listeners].filter((item) => item !== listener));
  };
}

export function setUploadProgress(attachmentId: string, ratio: number) {
  store.progress = new Map([...store.progress, [attachmentId, ratio]]);
  notify();
}

export function clearUploadProgress(attachmentIds: readonly string[]) {
  const ids = new Set(attachmentIds);
  store.progress = new Map([...store.progress].filter(([id]) => !ids.has(id)));
  notify();
}

// アップロードの途中でなければ undefined
export function useUploadProgress(attachmentId: string): number | undefined {
  return useSyncExternalStore(subscribe, () => store.progress.get(attachmentId));
}
