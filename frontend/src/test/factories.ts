import type { User } from "../api/auth";

export function makeUser(overrides: Partial<User> = {}): User {
  return {
    id: 7,
    email: "ana@example.com",
    first_name: "Ana",
    last_name: "Pérez",
    full_name: "Ana Pérez",
    language: "en",
    email_verified_at: "2026-01-01T00:00:00Z",
    has_password: true,
    is_admin: false,
    is_guest: false,
    avatar_url: null,
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}
