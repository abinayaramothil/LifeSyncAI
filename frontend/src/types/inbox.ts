export type PlatformType = "gmail" | "whatsapp" | "calendar" | "telegram" | "notes";
export type ConversationKind = "email" | "chat" | "event" | "note";
export type MessageDirection = "inbound" | "outbound" | "system";
export type InboxView = "all" | "unread" | "starred" | "pinned" | "archived";
export type IntegrationState =
  | "connected"
  | "not_connected"
  | "syncing"
  | "auth_required"
  | "sync_failed"
  | "sample";

export interface SourceAccount {
  id: string;
  platform: PlatformType;
  display_name: string;
  account_handle: string;
  status: string;
  last_synced_at: string | null;
  conversation_count: number;
  unread_count: number;
  integration_status?: string | null;
  last_error?: string | null;
  is_configured?: boolean | null;
}

export interface IntegrationInfo {
  provider: "gmail" | "calendar" | "notes" | "whatsapp";
  platform: PlatformType;
  display_name: string;
  status: IntegrationState;
  is_configured: boolean;
  supports_oauth: boolean;
  supports_sync: boolean;
  account_email: string | null;
  account_name: string | null;
  scopes: string[];
  last_synced_at: string | null;
  last_error: string | null;
  has_cursor: boolean;
  config_hint: string | null;
  details: Record<string, unknown>;
}

export interface OAuthStartResponse {
  provider: string;
  auth_url: string;
  state: string;
  scopes: string[];
}

export interface SyncResult {
  provider: string;
  status: string;
  items_fetched: number;
  items_created: number;
  items_updated: number;
  items_skipped: number;
  cursor_before: string | null;
  cursor_after: string | null;
  synced_at: string;
  message: string;
  sync_run_id: string | null;
}

export interface SyncRun {
  id: string;
  provider: string;
  trigger: string;
  status: string;
  items_fetched: number;
  items_created: number;
  items_updated: number;
  items_skipped: number;
  cursor_before: string | null;
  cursor_after: string | null;
  error_message: string | null;
  started_at: string;
  completed_at: string | null;
}

export interface NoteItem {
  id: string;
  conversation_id: string;
  title: string;
  body: string;
  is_markdown: boolean;
  is_pinned: boolean;
  is_starred: boolean;
  labels: Label[];
  created_at: string;
  updated_at: string;
}

export interface NoteCreateInput {
  title: string;
  body: string;
  is_markdown?: boolean;
  is_pinned?: boolean;
  is_starred?: boolean;
  label_ids?: string[];
}

export interface NoteUpdateInput {
  title?: string;
  body?: string;
  is_markdown?: boolean;
  is_pinned?: boolean;
  is_starred?: boolean;
  label_ids?: string[];
}

export interface InboxStats {
  all_count: number;
  unread_count: number;
  starred_count: number;
  pinned_count: number;
  archived_count: number;
}

export interface Label {
  id: string;
  name: string;
  color: string;
  conversation_count: number;
}

export interface Participant {
  name: string;
  handle: string;
  role?: string | null;
}

export interface Message {
  id: string;
  conversation_id: string;
  external_message_id: string | null;
  sender_name: string;
  sender_handle: string;
  direction: MessageDirection;
  subject: string | null;
  body: string;
  metadata: Record<string, unknown>;
  is_read: boolean;
  sent_at: string;
  created_at: string;
}

export interface ConversationSummary {
  id: string;
  source_account_id: string;
  platform: PlatformType;
  source_display_name: string;
  external_thread_id: string | null;
  title: string;
  subtitle: string | null;
  snippet: string;
  conversation_type: ConversationKind;
  participants: Participant[];
  metadata: Record<string, unknown>;
  unread_count: number;
  is_pinned: boolean;
  is_starred: boolean;
  is_archived: boolean;
  message_count: number;
  labels: Label[];
  last_message_at: string;
  created_at: string;
  updated_at: string;
}

export interface ConversationDetail extends ConversationSummary {
  messages: Message[];
}

export interface SearchMatch {
  conversation: ConversationSummary;
  matched_in: string[];
  matched_message: Message | null;
}

export interface SearchResponse {
  query: string;
  total: number;
  results: SearchMatch[];
}

export interface ConversationCreateInput {
  platform: PlatformType;
  title: string;
  subtitle?: string;
  sender_name?: string;
  sender_handle?: string;
  direction?: MessageDirection;
  subject?: string;
  body: string;
  label_ids?: string[];
  is_pinned?: boolean;
  is_starred?: boolean;
}

export interface ConversationUpdateInput {
  title?: string;
  is_pinned?: boolean;
  is_starred?: boolean;
  is_archived?: boolean;
  mark_read?: boolean;
  label_ids?: string[];
}
