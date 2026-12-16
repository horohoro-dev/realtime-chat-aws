import { useChangeAvatar, useRemoveAvatar } from "../api/queries/me.ts";

// ダイアログを閉じても、画像の変更の途中の状態と結果を開き直したときに出せるように、
// ダイアログの外の部品で持つ
export function useAvatarMutations() {
  return { changeAvatar: useChangeAvatar(), removeAvatar: useRemoveAvatar() };
}

export type AvatarMutations = ReturnType<typeof useAvatarMutations>;
