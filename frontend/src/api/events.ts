import { apiDelete, apiGet, apiPatch, apiPost } from "./client";

export interface Event {
  id: number;
  title: string;
  description: string | null;
  location: string | null;
  location_details: string | null;
  maps_link: string | null;
  starts_at: string;
  duration_minutes: number;
  registration_deadline_minutes_before: number | null;
  max_attendees: number | null;
  owner_id: number;
  owner_name: string;
  created_at: string;
}

export interface EventCreateInput {
  title: string;
  description?: string;
  location?: string;
  location_details?: string;
  maps_link?: string;
  starts_at: string;
  duration_minutes: number;
  registration_deadline_minutes_before?: number;
  max_attendees?: number | null;
}

export function listEvents(): Promise<Event[]> {
  return apiGet<Event[]>("/events");
}

export function getEvent(id: number): Promise<Event> {
  return apiGet<Event>(`/events/${id}`);
}

export function createEvent(data: EventCreateInput): Promise<Event> {
  return apiPost<Event>("/events", data);
}

export function updateEvent(
  id: number,
  data: EventCreateInput,
  notifyAttendees: boolean,
): Promise<Event> {
  return apiPatch<Event>(`/events/${id}`, { ...data, notify_attendees: notifyAttendees });
}

export function deleteEvent(id: number): Promise<void> {
  return apiDelete<void>(`/events/${id}`);
}

// A demo event's link is a dummy ("demo", is_demo true): demo events are not real and can't be shared.
export const DEMO_INVITE_TOKEN = "demo";

export function getInviteLink(eventId: number): Promise<{ invite_token: string; is_demo: boolean }> {
  return apiGet<{ invite_token: string; is_demo: boolean }>(`/events/${eventId}/invite-link`);
}

export interface EventAttendee {
  user_id: number;
  full_name: string;
  email: string;
  avatar_url: string | null;
  is_owner: boolean;
  comment: string | null;
}

export function listAttendees(eventId: number): Promise<EventAttendee[]> {
  return apiGet<EventAttendee[]>(`/events/${eventId}/attendees`);
}

export interface EventInvitePreview {
  id: number;
  title: string;
  description: string | null;
  location: string | null;
  location_details: string | null;
  maps_link: string | null;
  starts_at: string;
  duration_minutes: number;
  registration_deadline_minutes_before: number | null;
  max_attendees: number | null;
  spots_left: number | null;
  registration_open: boolean;
  owner_id: number;
  is_demo: boolean;
}

export function previewInvite(token: string): Promise<EventInvitePreview> {
  return apiGet<EventInvitePreview>(`/events/invite/${token}`);
}

export interface Attendance {
  id: number;
  event_id: number;
  user_id: number;
  comment: string | null;
  joined_at: string;
}

export function joinEvent(token: string, comment?: string): Promise<Attendance> {
  return apiPost<Attendance>(`/events/invite/${token}/join`, { comment: comment || undefined });
}

export function updateAttendance(eventId: number, comment: string | null): Promise<Attendance> {
  return apiPatch<Attendance>(`/events/${eventId}/attendance`, { comment });
}

export function leaveEvent(eventId: number): Promise<void> {
  return apiDelete<void>(`/events/${eventId}/attendance`);
}

export function endsAt(startsAt: string, durationMinutes: number): Date {
  return new Date(new Date(startsAt).getTime() + durationMinutes * 60000);
}

// Without an explicit deadline, registration closes when the event starts.
export function registrationDeadline(
  startsAt: string,
  registrationDeadlineMinutesBefore: number | null,
): Date {
  const minutesBefore = registrationDeadlineMinutesBefore ?? 0;
  return new Date(new Date(startsAt).getTime() - minutesBefore * 60000);
}

export function isRegistrationOpen(
  startsAt: string,
  registrationDeadlineMinutesBefore: number | null,
): boolean {
  return Date.now() < registrationDeadline(startsAt, registrationDeadlineMinutesBefore).getTime();
}
