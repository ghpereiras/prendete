import { createContext, useContext } from "react";
import type { ProfileUpdate, User } from "../api/auth";

// The context object and its hook live apart from AuthProvider (AuthContext.tsx): a file that exports a
// component can export nothing else, or Vite cannot hot-reload it (oxlint's only-export-components).
export interface AuthContextValue {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  loginWithGoogle: (credential: string, nonce: string) => Promise<void>;
  loginAsGuest: () => Promise<void>;
  logout: () => void;
  updateProfile: (update: ProfileUpdate) => Promise<void>;
}

export const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return ctx;
}
