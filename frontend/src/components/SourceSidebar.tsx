import { useState } from "react";
import {
  Archive,
  Inbox,
  Layers,
  Loader2,
  MailOpen,
  Moon,
  Pin,
  Plug,
  Plus,
  Star,
  Sun,
  Tag,
  X,
} from "lucide-react";
import type {
  InboxStats,
  InboxView,
  IntegrationInfo,
  Label,
  PlatformType,
  SourceAccount,
} from "../types/inbox";
import { formatRelativeTime, PLATFORM_STYLES } from "../utils/format";
import { getStatusBadgeMeta } from "./IntegrationsModal";
import { PlatformIcon } from "./SourceBadge";

const LABEL_COLORS = ["#6366f1", "#ef4444", "#10b981", "#0ea5e9", "#f59e0b", "#a855f7", "#14b8a6"];

interface SourceSidebarProps {
  sources: SourceAccount[];
  integrations: IntegrationInfo[];
  syncingProviders: Record<string, boolean>;
  stats: InboxStats | null;
  labels: Label[];
  activeView: InboxView;
  activeSource: PlatformType | null;
  activeLabelId: string | null;
  darkMode: boolean;
  onSelectView: (view: InboxView) => void;
  onSelectSource: (source: PlatformType) => void;
  onSelectLabel: (labelId: string) => void;
  onCreateLabel: (name: string, color: string) => Promise<void>;
  onToggleTheme: () => void;
  onOpenCompose: () => void;
  onOpenIntegrations: () => void;
  onCloseMobile?: () => void;
}

export function SourceSidebar({
  sources,
  integrations,
  syncingProviders,
  stats,
  labels,
  activeView,
  activeSource,
  activeLabelId,
  darkMode,
  onSelectView,
  onSelectSource,
  onSelectLabel,
  onCreateLabel,
  onToggleTheme,
  onOpenCompose,
  onOpenIntegrations,
  onCloseMobile,
}: SourceSidebarProps) {
  const [addingLabel, setAddingLabel] = useState(false);
  const [labelName, setLabelName] = useState("");
  const [labelColor, setLabelColor] = useState(LABEL_COLORS[0]);
  const [submitting, setSubmitting] = useState(false);

  const integrationByPlatform = new Map<PlatformType, IntegrationInfo>();
  for (const item of integrations) {
    integrationByPlatform.set(item.platform, item);
  }
  const connectedCount = integrations.filter((i) => i.status === "connected").length;

  const views: { id: InboxView; label: string; icon: typeof Inbox; count: number }[] = [
    { id: "all", label: "All Inbox", icon: Inbox, count: stats?.all_count ?? 0 },
    { id: "unread", label: "Unread", icon: MailOpen, count: stats?.unread_count ?? 0 },
    { id: "starred", label: "Starred", icon: Star, count: stats?.starred_count ?? 0 },
    { id: "pinned", label: "Pinned", icon: Pin, count: stats?.pinned_count ?? 0 },
    { id: "archived", label: "Archived", icon: Archive, count: stats?.archived_count ?? 0 },
  ];

  async function handleLabelSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!labelName.trim() || submitting) return;
    setSubmitting(true);
    try {
      await onCreateLabel(labelName.trim(), labelColor);
      setLabelName("");
      setAddingLabel(false);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <aside className="flex h-full w-64 shrink-0 flex-col border-r border-slate-200 bg-white dark:border-slate-800/80 dark:bg-[#0d131f]">
      {/* Brand header */}
      <div className="flex items-center justify-between border-b border-slate-200/80 px-4 py-3.5 dark:border-slate-800/70">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 text-white shadow-sm shadow-indigo-500/30">
            <Layers className="h-4 w-4" />
          </div>
          <div>
            <div className="text-sm font-semibold leading-none tracking-tight text-slate-900 dark:text-white">
              LifeSync AI
            </div>
            <div className="mt-1 flex items-center gap-1.5 text-[10px] font-medium text-slate-500 dark:text-slate-400">
              <span className="inline-block h-1.5 w-1.5 rounded-full bg-emerald-500" />
              Stage 2 · Live Integrations
            </div>
          </div>
        </div>
        {onCloseMobile && (
          <button
            type="button"
            onClick={onCloseMobile}
            className="rounded-lg p-1 text-slate-500 hover:bg-slate-100 lg:hidden dark:hover:bg-slate-800"
            aria-label="Close sidebar"
          >
            <X className="h-4 w-4" />
          </button>
        )}
      </div>

      {/* Primary CTAs */}
      <div className="space-y-1.5 px-3 pt-3">
        <button
          type="button"
          onClick={onOpenCompose}
          className="flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 px-3 py-2 text-xs font-medium text-white shadow-sm shadow-indigo-500/20 transition hover:bg-indigo-500 active:scale-[0.99]"
        >
          <Plus className="h-3.5 w-3.5" />
          New Note / Message
        </button>
        <button
          type="button"
          onClick={onOpenIntegrations}
          className="flex w-full items-center justify-between rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5 text-[11px] font-medium text-slate-700 transition hover:bg-slate-100 dark:border-slate-800 dark:bg-slate-900/70 dark:text-slate-200 dark:hover:bg-slate-800"
        >
          <span className="flex items-center gap-2">
            <Plug className="h-3.5 w-3.5 text-indigo-500" />
            Integrations
          </span>
          <span className="rounded-full bg-emerald-500/12 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-700 tabular-nums dark:text-emerald-300">
            {connectedCount}/{integrations.length || 4} live
          </span>
        </button>
      </div>

      {/* Scrollable nav */}
      <nav className="pane-scroll flex-1 overflow-y-auto px-2.5 py-3">
        {/* Smart Views */}
        <div className="mb-4">
          <p className="px-2 pb-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-400 dark:text-slate-500">
            Inbox
          </p>
          <ul className="space-y-0.5">
            {views.map(({ id, label, icon: Icon, count }) => {
              const active = !activeSource && !activeLabelId && activeView === id;
              return (
                <li key={id}>
                  <button
                    type="button"
                    onClick={() => onSelectView(id)}
                    className={`flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-[13px] font-medium transition ${
                      active
                        ? "bg-indigo-500/12 text-indigo-700 dark:bg-indigo-500/20 dark:text-indigo-300"
                        : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800/70"
                    }`}
                  >
                    <span className="flex items-center gap-2.5">
                      <Icon className="h-4 w-4 opacity-80" />
                      {label}
                    </span>
                    <span
                      className={`rounded-full px-1.5 py-0.5 text-[10px] font-semibold tabular-nums ${
                        active
                          ? "bg-indigo-500/20 text-indigo-700 dark:text-indigo-200"
                          : "text-slate-400 dark:text-slate-500"
                      }`}
                    >
                      {count}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </div>

        {/* Sources */}
        <div className="mb-4">
          <div className="flex items-center justify-between px-2 pb-1.5">
            <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 dark:text-slate-500">
              Sources
            </p>
            <button
              type="button"
              onClick={onOpenIntegrations}
              className="rounded px-1.5 py-0.5 text-[9px] font-medium text-indigo-600 transition hover:bg-indigo-500/10 dark:text-indigo-400"
            >
              Manage
            </button>
          </div>
          <ul className="space-y-0.5">
            {sources.map((src) => {
              const active = activeSource === src.platform && !activeLabelId;
              const style = PLATFORM_STYLES[src.platform];
              const integration = integrationByPlatform.get(src.platform);
              const isSyncing = Boolean(
                integration && (syncingProviders[integration.provider] || integration.status === "syncing")
              );
              const effectiveStatus = isSyncing
                ? "syncing"
                : integration?.status || src.integration_status || src.status;
              const statusMeta = getStatusBadgeMeta(effectiveStatus);
              const syncedHint = integration?.last_synced_at
                ? ` · synced ${formatRelativeTime(integration.last_synced_at)}`
                : "";

              return (
                <li key={src.id}>
                  <button
                    type="button"
                    onClick={() => onSelectSource(src.platform)}
                    title={`${src.display_name}: ${statusMeta.label}${syncedHint}`}
                    className={`flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-[13px] font-medium transition ${
                      active
                        ? "bg-slate-100 text-slate-900 dark:bg-slate-800/90 dark:text-white"
                        : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800/60"
                    }`}
                  >
                    <span className="flex items-center gap-2.5 truncate">
                      <span
                        className={`relative flex h-6 w-6 shrink-0 items-center justify-center rounded-md ${style.bg} ${style.text}`}
                      >
                        <PlatformIcon platform={src.platform} className="h-3.5 w-3.5" />
                        {src.platform !== "telegram" && (
                          <span
                            className={`absolute -bottom-0.5 -right-0.5 h-2 w-2 rounded-full ring-2 ring-white dark:ring-[#0d131f] ${statusMeta.dotClass}`}
                          />
                        )}
                      </span>
                      <span className="truncate">{src.display_name}</span>
                    </span>
                    <span className="flex items-center gap-1.5">
                      {isSyncing && <Loader2 className="h-3 w-3 animate-spin text-indigo-500" />}
                      {src.unread_count > 0 && (
                        <span className="rounded-full bg-indigo-600 px-1.5 py-0.5 text-[10px] font-semibold leading-none text-white tabular-nums">
                          {src.unread_count}
                        </span>
                      )}
                      {src.unread_count === 0 && (
                        <span className="text-[10px] text-slate-400 tabular-nums dark:text-slate-500">
                          {src.conversation_count}
                        </span>
                      )}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </div>

        {/* Labels */}
        <div>
          <div className="flex items-center justify-between px-2 pb-1.5">
            <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 dark:text-slate-500">
              Labels
            </p>
            <button
              type="button"
              onClick={() => setAddingLabel((v) => !v)}
              className="rounded p-0.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800 dark:hover:text-slate-200"
              title="Add custom label"
            >
              <Plus className="h-3.5 w-3.5" />
            </button>
          </div>

          {addingLabel && (
            <form
              onSubmit={handleLabelSubmit}
              className="mb-2 rounded-lg border border-slate-200 bg-slate-50 p-2 dark:border-slate-700/80 dark:bg-slate-900"
            >
              <input
                type="text"
                autoFocus
                placeholder="Label name…"
                value={labelName}
                onChange={(e) => setLabelName(e.target.value)}
                className="w-full rounded-md border border-slate-200 bg-white px-2 py-1 text-xs outline-none focus:border-indigo-500 dark:border-slate-700 dark:bg-slate-950"
              />
              <div className="mt-2 flex items-center justify-between">
                <div className="flex items-center gap-1">
                  {LABEL_COLORS.map((hex) => (
                    <button
                      key={hex}
                      type="button"
                      onClick={() => setLabelColor(hex)}
                      style={{ backgroundColor: hex }}
                      className={`h-3.5 w-3.5 rounded-full transition ${
                        labelColor === hex
                          ? "ring-2 ring-indigo-500 ring-offset-1 dark:ring-offset-slate-900"
                          : ""
                      }`}
                    />
                  ))}
                </div>
                <button
                  type="submit"
                  disabled={!labelName.trim() || submitting}
                  className="rounded bg-indigo-600 px-2 py-0.5 text-[11px] font-medium text-white disabled:opacity-50"
                >
                  Add
                </button>
              </div>
            </form>
          )}

          <ul className="space-y-0.5">
            {labels.map((lbl) => {
              const active = activeLabelId === lbl.id;
              return (
                <li key={lbl.id}>
                  <button
                    type="button"
                    onClick={() => onSelectLabel(lbl.id)}
                    className={`flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-[13px] font-medium transition ${
                      active
                        ? "bg-slate-100 text-slate-900 dark:bg-slate-800/90 dark:text-white"
                        : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800/60"
                    }`}
                  >
                    <span className="flex items-center gap-2.5 truncate">
                      <Tag className="h-3.5 w-3.5 shrink-0" style={{ color: lbl.color }} />
                      <span className="truncate">{lbl.name}</span>
                    </span>
                    <span className="text-[10px] text-slate-400 tabular-nums dark:text-slate-500">
                      {lbl.conversation_count}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      </nav>

      {/* Footer utility bar */}
      <div className="flex items-center justify-between border-t border-slate-200/80 px-3 py-2.5 dark:border-slate-800/70">
        <div className="text-[11px] text-slate-500 dark:text-slate-400">
          <kbd className="rounded border border-slate-200 bg-slate-100 px-1 py-0.5 text-[10px] dark:border-slate-700 dark:bg-slate-800">
            Ctrl+K
          </kbd>{" "}
          to search
        </div>
        <button
          type="button"
          onClick={onToggleTheme}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-2 py-1 text-[11px] font-medium text-slate-600 transition hover:bg-slate-100 dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800"
          title="Toggle color theme"
        >
          {darkMode ? (
            <Sun className="h-3.5 w-3.5 text-amber-400" />
          ) : (
            <Moon className="h-3.5 w-3.5" />
          )}
          {darkMode ? "Light" : "Dark"}
        </button>
      </div>
    </aside>
  );
}
