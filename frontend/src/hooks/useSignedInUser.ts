import { useOutletContext } from "react-router";
import type { components } from "../api/schema.d.ts";

type Me = components["schemas"]["Me"];

export type SignedInUser = Me & { display_name: string };

// RootLayout はログインを確かめてから、表示名を決めたその利用者を Outlet の context に渡して子の画面を描く
export function useSignedInUser(): SignedInUser {
  return useOutletContext<SignedInUser>();
}
