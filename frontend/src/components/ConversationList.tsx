import type { RefObject } from "react";
import {
  AlertTriangle,
  Link2,
  Loader2,
  Menu,
  Plus,
  RefreshCw,
  Search,
  SearchX,
  Settings2,
  X,
} from "lucide-react";
import type { ConversationSummary, IntegrationInfo } from "../types/inbox";
import { formatRelativeTime } from "../utils/format";
import { ConversationItem } from "./ConversationItem";
import { EmptyState } from "./EmptyState";
import { getStatusBadgeMeta } from "./IntegrationsModal";

interface ConversationListProps {
  heading: string;
  subheading?: string;
  conversations: ConversationSummary[];
  selectedId: string | null;
  loading: boolean;
  searchQuery: string;
  quickFilter: "all" | "unread" | "pinned";
  matchedInMap: Record<string, string[]>;
  searchInputRef: RefObject<HTMLInputElement>;
  activeIntegration?: IntegrationInfo | null;
  isActiveSyncing?: boolean;
  onSearchChange: (q: string) => void;
  onQuickFilterChange: (filter: "all" | "unread" | "pinned") => void;
  onSelectConversation: (id: string) => void;
  onOpenMobileSidebar: () => void;
  onSyncActiveIntegration?: () => void;
  onConnectActiveIntegration?: () => void;
  onOpenIntegrations?: () => void;
  onOpenCompose?: () => void;
}

export function ConversationList({
  heading,
  subheading,
  conversations,
  selectedId,
  loading,
  searchQuery,
  quickFilter,
  matchedInMap,
  searchInputRef,
  activeIntegration,
  isActiveSyncing = false,
  onSearchChange,
  onQuickFilterChange,
  onSelectConversation,
  onOpenMobileSidebar,
  onSyncActiveIntegration,
  onConnectActiveIntegration,
  onOpenIntegrations,
  onOpenCompose,
}: ConversationListProps) {
  const pinned = conversations.filter((c) => c.is_pinned);
  const rest = conversations.filter((c) => !c.is_pinned);
  const showSections = !searchQuery.trim() && pinned.length > 0 && rest.length > 0;

  const statusMeta = activeIntegration
    ? getStatusBadgeMeta(isActiveSyncing ? "syncing" : activeIntegration.status)
    : null;

  return (
    <section className="flex h-full w-full flex-col border-r border-slate-200 bg-white md:w-[330px] lg:w-[356px] lg:shrink-0 dark:border-slate-800/80 dark:bg-[#0f1623]">
      {/* Header */}
      <div className="border-b border-slate-200/80 px-3.5 pb-3 pt-3.5 dark:border-slate-800/70">
        <div className="flex items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-2">
            <button
              type="button"
              onClick={onOpenMobileSidebar}
              className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 lg:hidden dark:hover:bg-slate-800"
              aria-label="Open sources menu"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="min-w-0">
              <h2 className="truncate text-sm font-semibold text-slate-900 dark:text-white">
                {heading}
              </h2>
              {subheading && (
                <p className="truncate text-[11px] text-slate-500 dark:text-slate-400">
                  {subheading}
                </p>
              )}
            </div>
          </div>
          <span className="shrink-0 rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600 tabular-nums dark:bg-slate-800 dark:text-slate-300">
            {conversations.length}
          </span>
        </div>

        {/* Contextual Integration Status Strip when viewing a single real source */}
        {activeIntegration && statusMeta && (
          <div className="mt-2.5 rounded-xl border border-slate-200/90 bg-slate-50 px-2.5 py-2 dark:border-slate-800 dark:bg-[#0b0f17]">
            <div className="flex items-center justify-between gap-2">
              <div className="min-w-0">
                <span
                  className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[10px] font-semibold ring-1 ring-inset ${statusMeta.pillClass}`}
                >
                  {isActiveSyncing ? (
                    <Loader2 className="h-2.5 w-2.5 animate-spin" />
                  ) : (
                    <span className={`h-1.5 w-1.5 rounded-full ${statusMeta.dotClass}`} />
                  )}
                  {statusMeta.label}
                </span>
                {activeIntegration.last_synced_at && (
                  <p className="mt-1 truncate text-[10px] text-slate-400 dark:text-slate-500">
                    Synced {formatRelativeTime(activeIntegration.last_synced_at)}
                  </p>
                )}
              </div>

              <div className="flex shrink-0 items-center gap-1">
                {activeIntegration.supports_sync &&
                  (activeIntegration.status === "connected" ||
                    activeIntegration.status === "sync_failed") &&
                  onSyncActiveIntegration && (
                    <button
                      type="button"
                      disabled={isActiveSyncing}
                      onClick={onSyncActiveIntegration}
                      className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-2 py-1 text-[10px] font-medium text-white transition hover:bg-indigo-500 disabled:opacity-50"
                    >
                      <RefreshCw className={`h-3 w-3 ${isActiveSyncing ? "animate-spin" : ""}`} />
                      {isActiveSyncing ? "Syncing…" : "Sync"}
                    </button>
                  )}

                {activeIntegration.supports_oauth &&
                  (activeIntegration.status === "not_connected" ||
                    activeIntegration.status === "auth_required") &&
                  onConnectActiveIntegration && (
                    <button
                      type="button"
                      onClick={onConnectActiveIntegration}
                      className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-2 py-1 text-[10px] font-medium text-white transition hover:bg-indigo-500"
                    >
                      <Link2 className="h-3 w-3" />
                      {activeIntegration.status === "auth_required" ? "Reconnect" : "Connect"}
                    </button>
                  )}

                {activeIntegration.provider === "notes" && onOpenCompose && (
                  <button
                    type="button"
                    onClick={onOpenCompose}
                    className="inline-flex items-center gap-1 rounded-lg bg-amber-600 px-2 py-1 text-[10px] font-medium text-white transition hover:bg-amber-500"
                  >
                    <Plus className="h-3 w-3" />
                    New Note
                  </button>
                )}

                {onOpenIntegrations && (
                  <button
                    type="button"
                    onClick={onOpenIntegrations}
                    className="rounded-lg border border-slate-200 p-1 text-slate-500 transition hover:bg-slate-200/70 dark:border-slate-700 dark:text-slate-400 dark:hover:bg-slate-800"
                    title="Manage integration settings"
                  >
                    <Settings2 className="h-3 w-3" />
                  </button>
                )}
              </div>
            </div>

            {activeIntegration.last_error && (
              <p className="mt-1.5 flex items-start gap-1 text-[10px] text-amber-700 dark:text-amber-300">
                <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" />
                <span className="line-clamp-2">{activeIntegration.last_error}</span>
              </p>
            )}
          </div>
        )}

        {/* Search box */}
        <div className="relative mt-3">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
          <input
            ref={searchInputRef}
            type="text"
            value={searchQuery}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Search across all sources… (/)"
            className="w-full rounded-lg border border-slate-200 bg-slate-50 py-1.5 pl-8 pr-8 text-xs text-slate-900 outline-none transition placeholder:text-slate-400 focus:border-indigo-500 focus:bg-white dark:border-slate-700/80 dark:bg-[#0b0f17] dark:text-slate-100 dark:focus:border-indigo-500 dark:focus:bg-[#0b0f17]"
          />
          {searchQuery && (
            <button
              type="button"
              onClick={() => onSearchChange("")}
              className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-0.5 text-slate-400 hover:bg-slate-200 hover:text-slate-700 dark:hover:bg-slate-800 dark:hover:text-slate-200"
              aria-label="Clear search"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </div>

        {/* Quick filter chips */}
        {!searchQuery.trim() && (
          <div className="mt-2.5 flex items-center gap-1.5">
            {(["all", "unread", "pinned"] as const).map((chip) => (
              <button
                key={chip}
                type="button"
                onClick={() => onQuickFilterChange(chip)}
                className={`rounded-full px-2.5 py-0.5 text-[11px] font-medium capitalize transition ${
                  quickFilter === chip
                    ? "bg-slate-900 text-white dark:bg-indigo-500/25 dark:text-indigo-200"
                    : "bg-slate-100 text-slate-600 hover:bg-slate-200/80 dark:bg-slate-800/70 dark:text-slate-400 dark:hover:text-slate-200"
                }`}
              >
                {chip}
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Scrollable conversation items */}
      <div className="pane-scroll flex-1 overflow-y-auto">
        {loading ? (
          <div className="space-y-3 p-4">
            {[1, 2, 3, 4, 5].map((n) => (
              <div key={n} className="flex animate-pulse gap-3">
                <div className="h-10 w-10 rounded-full bg-slate-200 dark:bg-slate-800" />
                <div className="flex-1 space-y-2 py-1">
                  <div className="h-3 w-2/3 rounded bg-slate-200 dark:bg-slate-800" />
                  <div className="h-2.5 w-full rounded bg-slate-100 dark:bg-slate-800/70" />
                </div>
              </div>
            ))}
          </div>
        ) : conversations.length === 0 ? (
          <EmptyState
            icon={<SearchX className="h-5 w-5" />}
            title={searchQuery.trim() ? "No matching messages" : "Nothing here yet"}
            description={
              searchQuery.trim()
                ? `No conversations matched "${searchQuery.trim()}" across your unified inbox.`
                : "Connect a real source, run a sync, or create a new note."
            }
          />
        ) : showSections ? (
          <>
            <div className="bg-slate-50 px-3.5 py-1 text-[10px] font-semibold uppercase tracking-wider text-slate-400 dark:bg-slate-900/60 dark:text-slate-500">
              Pinned · {pinned.length}
            </div>
            {pinned.map((c) => (
              <ConversationItem
                key={c.id}
                conversation={c}
                selected={c.id === selectedId}
                searchQuery={searchQuery}
                matchedIn={matchedInMap[c.id]}
                onSelect={() => onSelectConversation(c.id)}
              />
            ))}
            <div className="bg-slate-50 px-3.5 py-1 text-[10px] font-semibold uppercase tracking-wider text-slate-400 dark:bg-slate-900/60 dark:text-slate-500">
              Recent · {rest.length}
            </div>
            {rest.map((c) => (
              <ConversationItem
                key={c.id}
                conversation={c}
                selected={c.id === selectedId}
                searchQuery={searchQuery}
                matchedIn={matchedInMap[c.id]}
                onSelect={() => onSelectConversation(c.id)}
              />
            ))}
          </>
        ) : (
          conversations.map((c) => (
            <ConversationItem
              key={c.id}
              conversation={c}
              selected={c.id === selectedId}
              searchQuery={searchQuery}
              matchedIn={matchedInMap[c.id]}
              onSelect={() => onSelectConversation(c.id)}
            />
          ))
        )}
      </div>
    </section>
  );
}
