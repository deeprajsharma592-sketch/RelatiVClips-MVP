"use client";

import { createContext, useContext } from "react";
import { useAuth } from "@/lib/AuthContext";

export const EditOwner = createContext("");
export function useDashboardEditAccess() {
  const owner = useContext(EditOwner);
  const { user } = useAuth();
  return !!owner && owner === user?.id;
}
