import type { Language } from "../i18n";
import { API_URL, ApiError, apiDelete, apiGet, apiPatch, apiPost } from "./client";

export interface User {
  id: number;
  email: string;
  first_name: string;
  last_name: string;
  full_name: string;
  language: Language;
  email_verified_at: string | null;
  has_password: boolean;
  is_admin: boolean;
  is_guest: boolean;
  avatar_url: string | null;
  created_at: string;
}

interface TokenResponse {
  access_token: string;
  token_type: string;
}

export async function login(email: string, password: string): Promise<string> {
  const body = new URLSearchParams({ username: email, password });
  const response = await fetch(`${API_URL}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body,
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new ApiError(response.status, data.detail ?? "Could not log in");
  }
  const data: TokenResponse = await response.json();
  return data.access_token;
}

export async function loginWithGoogle(
  credential: string,
  nonce: string,
  language: Language,
): Promise<string> {
  // A rejected Google credential answers 401. That is the result of this call, not a dead session, so it must
  // reach the caller (GoogleCallback shows the error) instead of redirecting to /login.
  const data = await apiPost<TokenResponse>(
    "/auth/google",
    { credential, nonce, language },
    { unauthenticated: true },
  );
  return data.access_token;
}

// Starts a demo account with sample data (see app/guests.py). It lasts a day and cannot touch real data.
export async function startGuestSession(language: Language): Promise<string> {
  const data = await apiPost<TokenResponse>("/guest", { language });
  return data.access_token;
}

// Invite token of the demo's sample event, owned by one of its made-up friends: the only way to reach it,
// as with any event, is through its invite link.
export function getSampleInvite(): Promise<{ event_invite_token: string | null }> {
  return apiGet<{ event_invite_token: string | null }>("/guest/sample-invite");
}

export function register(
  email: string,
  firstName: string,
  lastName: string,
  password: string,
  language: Language,
  avatarBase64?: string | null,
): Promise<User> {
  return apiPost<User>("/users", {
    email,
    first_name: firstName,
    last_name: lastName,
    password,
    language,
    avatar_base64: avatarBase64 || undefined,
  });
}

export function getCurrentUser(): Promise<User> {
  return apiGet<User>("/users/me");
}

export interface ProfileUpdate {
  firstName?: string;
  lastName?: string;
  language?: Language;
  avatarBase64?: string;
  removeAvatar?: boolean;
}

export function updateProfile(update: ProfileUpdate): Promise<User> {
  return apiPatch<User>("/users/me", {
    first_name: update.firstName,
    last_name: update.lastName,
    language: update.language,
    avatar_base64: update.avatarBase64,
    remove_avatar: update.removeAvatar ?? false,
  });
}

export function changePassword(currentPassword: string, newPassword: string): Promise<void> {
  return apiPatch<void>("/users/me/password", {
    current_password: currentPassword,
    new_password: newPassword,
  });
}

export function deleteAccount(): Promise<void> {
  return apiDelete<void>("/users/me");
}

export function verifyEmail(token: string): Promise<void> {
  return apiPost<void>("/auth/verify-email", { token });
}

export function resendVerification(email: string, language?: Language): Promise<void> {
  return apiPost<void>("/auth/resend-verification", { email, language });
}

export function requestPasswordReset(email: string, language?: Language): Promise<void> {
  return apiPost<void>("/auth/password-reset/request", { email, language });
}

export function confirmPasswordReset(token: string, newPassword: string): Promise<void> {
  return apiPost<void>("/auth/password-reset/confirm", { token, new_password: newPassword });
}
