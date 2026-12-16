// 最後に開いたルームを、利用者ごとのキーでブラウザに覚えておく
function storageKey(publicId: string) {
  return `rc:last-room:${publicId}`;
}

// localStorage は、ブラウザがサイトのデータの保存を禁じていると、触れただけで例外を出す
export function readLastRoomId(publicId: string): number | null {
  try {
    const value = window.localStorage.getItem(storageKey(publicId));
    const roomId = Number(value);
    return value !== null && Number.isSafeInteger(roomId) && roomId > 0 ? roomId : null;
  } catch {
    return null;
  }
}

export function saveLastRoomId(publicId: string, roomId: number) {
  try {
    window.localStorage.setItem(storageKey(publicId), String(roomId));
  } catch {
    // 保存できなくても、次に / を開いたときに一覧の先頭のルームを開くだけなので、そのまま続ける
  }
}
