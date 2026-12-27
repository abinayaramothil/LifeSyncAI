import { useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  ExternalLink,
  KeyRound,
  Link2,
  Loader2,
  RefreshCw,
  ShieldCheck,
  Unplug,
  X,
  XCircle,
} from "lucide-react";
import { api } from "../api/client";
import type { IntegrationInfo, IntegrationState, SyncRun } from "../types/inbox";
import { formatFullTimestamp, formatRelativeTime, PLATFORM_STYLES } from "../utils/format";
import { PlatformIcon } from "./SourceBadge";

interface IntegrationsModalProps {
  integrations: IntegrationInfo[];
  syncingProviders: Record<string, boolean>;
  onClose: () => void;
  onConnect: (provider: "gmail" | "calendar") => Promise<void>;
  onSync: (provider: "gmail" | "calendar") => Promise<void>;
  onDisconnect: (provider: "gmail" | "calendar") => Promise<void>;
  onOpenNewNote: () => void;
}

export function getStatusBadgeMeta(status: IntegrationState | string): {
  label: string;
  dotClass: string;
  pillClass: string;
} {
  switch (status) {
    case "connected":
      return {
        label: "Connected",
        dotClass: "bg-emerald-500",
        pillClass:
          "bg-emerald-500/12 text-emerald-700 ring-emerald-500/30 dark:text-emerald-300",
      };
    case "syncing":
      return {
        label: "Synchronizing",
        dotClass: "bg-indigo-500 animate-pulse",
        pillClass:
          "bg-indigo-500/15 text-indigo-700 ring-indigo-500/30 dark:text-indigo-300",
      };
    case "auth_required":
      return {
        label: "Authentication required",
        dotClass: "bg-amber-500",
        pillClass:
          "bg-amber-500/15 text-amber-700 ring-amber-500/30 dark:text-amber-300",
      };
    case "sync_failed":
      return {
        label: "Sync failed",
        dotClass: "bg-rose-500",
        pillClass: "bg-rose-500/15 text-rose-700 ring-rose-500/30 dark:text-rose-300",
      };
    default:
      return {
        label: "Not connected",
        dotClass: "bg-slate-400 dark:bg-slate-600",
        pillClass:
          "bg-slate-500/10 text-slate-600 ring-slate-500/20 dark:text-slate-400",
      };
  }
}

export function IntegrationsModal({
  integrations,
  syncingProviders,
  onClose,
  onConnect,
  onSync,
  onDisconnect,
  onOpenNewNote,
}: IntegrationsModalProps) {
  const [runs, setRuns] = useState<SyncRun[]>([]);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    api
      .getSyncRuns(undefined, 8)
      .then(setRuns)
      .catch(() => {
        // non-blocking
      });
  }, [integrations]);

  async function runAction(key: string, fn: () => Promise<void>) {
    setBusyAction(key);
    setActionError(null);
    try {
      await fn();
      const refreshedRuns = await api.getSyncRuns(undefined, 8);
      setRuns(refreshedRuns);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Integration action failed.");
    } finally {
      setBusyAction(null);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/65 p-4 backdrop-blur-xs">
      <div className="flex max-h-[88vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl dark:border-slate-700/80 dark:bg-[#0f1623]">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-slate-200/80 px-5 py-4 dark:border-slate-800">
          <div>
            <h2 className="text-sm font-semibold text-slate-900 dark:text-white">
              Data Source Integrations
            </h2>
            <p className="mt-0.5 text-[11px] text-slate-500 dark:text-slate-400">
              Connect Gmail, Google Calendar, Persistent Notes, and WhatsApp Business Cloud API
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800 dark:hover:text-slate-200"
            aria-label="Close integrations modal"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Body */}
        <div className="pane-scroll flex-1 space-y-4 overflow-y-auto p-5">
          {actionError && (
            <div className="flex items-start gap-2 rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-700 dark:text-rose-300">
              <XCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{actionError}</span>
            </div>
          )}

          <div className="space-y-3">
            {integrations.map((item) => {
              const isSyncing = Boolean(syncingProviders[item.provider]) || item.status === "syncing";
              const effectiveStatus: IntegrationState = isSyncing ? "syncing" : item.status;
              const badge = getStatusBadgeMeta(effectiveStatus);
              const style = PLATFORM_STYLES[item.platform];
              const isOAuth = item.provider === "gmail" || item.provider === "calendar";
              const isConnected = item.status === "connected";
              const needsAuth = item.status === "auth_required";
              const waDetails =
                item.provider === "whatsapp"
                  ? (item.details as {
                      webhook_endpoint?: string;
                      signature_verification_enabled?: boolean;
                      has_verify_token?: boolean;
                      has_access_token?: boolean;
                      has_phone_number_id?: boolean;
                      has_app_secret?: boolean;
                      privacy_notice?: string;
                    })
                  : null;

              return (
                <div
                  key={item.provider}
                  className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 dark:border-slate-800 dark:bg-[#0b0f17]"
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="flex items-start gap-3">
                      <span
                        className={`mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl ${style.bg} ${style.text}`}
                      >
                        <PlatformIcon platform={item.platform} className="h-4 w-4" />
                      </span>
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <h3 className="text-[13px] font-semibold text-slate-900 dark:text-white">
                            {item.display_name}
                          </h3>
                          <span
                            className={`inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[10px] font-semibold ring-1 ring-inset ${badge.pillClass}`}
                          >
                            {isSyncing ? (
                              <Loader2 className="h-2.5 w-2.5 animate-spin" />
                            ) : (
                              <span className={`h-1.5 w-1.5 rounded-full ${badge.dotClass}`} />
                            )}
                            {badge.label}
                          </span>
                        </div>

                        <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-slate-500 dark:text-slate-400">
                          {item.account_email && <span>{item.account_email}</span>}
                          {item.last_synced_at ? (
                            <span
                              className="inline-flex items-center gap-1"
                              title={formatFullTimestamp(item.last_synced_at)}
                            >
                              <Clock className="h-3 w-3" />
                              Last synced {formatRelativeTime(item.last_synced_at)}
                            </span>
                          ) : (
                            <span>Never synced</span>
                          )}
                        </div>
                      </div>
                    </div>

                    {/* Action buttons */}
                    <div className="flex flex-wrap items-center gap-1.5">
                      {isOAuth && (isConnected || item.status === "sync_failed") && (
                        <>
                          <button
                            type="button"
                            disabled={isSyncing || busyAction !== null}
                            onClick={() =>
                              void runAction(`sync-${item.provider}`, () =>
                                onSync(item.provider as "gmail" | "calendar")
                              )
                            }
                            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-2.5 py-1.5 text-[11px] font-medium text-white transition hover:bg-indigo-500 disabled:opacity-50"
                          >
                            <RefreshCw
                              className={`h-3 w-3 ${isSyncing ? "animate-spin" : ""}`}
                            />
                            {isSyncing ? "Syncing…" : "Sync Now"}
                          </button>
                          <button
                            type="button"
                            disabled={isSyncing || busyAction !== null}
                            onClick={() =>
                              void runAction(`disc-${item.provider}`, () =>
                                onDisconnect(item.provider as "gmail" | "calendar")
                              )
                            }
                            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-[11px] font-medium text-slate-600 transition hover:bg-rose-50 hover:text-rose-600 disabled:opacity-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-rose-500/15 dark:hover:text-rose-400"
                          >
                            <Unplug className="h-3 w-3" />
                            Disconnect
                          </button>
                        </>
                      )}

                      {isOAuth && (!isConnected && item.status !== "sync_failed") && (
                        <button
                          type="button"
                          disabled={busyAction !== null}
                          onClick={() =>
                            void runAction(`conn-${item.provider}`, () =>
                              onConnect(item.provider as "gmail" | "calendar")
                            )
                          }
                          className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-[11px] font-medium text-white transition disabled:opacity-50 ${
                            needsAuth
                              ? "bg-amber-600 hover:bg-amber-500"
                              : "bg-indigo-600 hover:bg-indigo-500"
                          }`}
                        >
                          {busyAction === `conn-${item.provider}` ? (
                            <Loader2 className="h-3 w-3 animate-spin" />
                          ) : needsAuth ? (
                            <KeyRound className="h-3 w-3" />
                          ) : (
                            <Link2 className="h-3 w-3" />
                          )}
                          {needsAuth ? `Reconnect ${item.display_name}` : `Connect ${item.display_name}`}
                          <ExternalLink className="h-2.5 w-2.5 opacity-80" />
                        </button>
                      )}

                      {item.provider === "notes" && (
                        <button
                          type="button"
                          onClick={() => {
                            onClose();
                            onOpenNewNote();
                          }}
                          className="inline-flex items-center gap-1.5 rounded-lg bg-amber-600 px-3 py-1.5 text-[11px] font-medium text-white transition hover:bg-amber-500"
                        >
                          Create Note
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Error / Auth alert */}
                  {item.last_error && (
                    <div className="mt-3 flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-[11px] text-amber-800 dark:text-amber-300">
                      <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                      <span>{item.last_error}</span>
                    </div>
                  )}

                  {/* Missing configuration hint */}
                  {!item.is_configured && item.config_hint && (
                    <div className="mt-3 rounded-lg border border-slate-200 bg-white px-3 py-2 text-[11px] text-slate-600 dark:border-slate-800 dark:bg-slate-900/70 dark:text-slate-400">
                      {item.config_hint}
                    </div>
                  )}

                  {/* WhatsApp Business Cloud API transparency details */}
                  {waDetails && (
                    <div className="mt-3 space-y-2 rounded-lg border border-slate-200 bg-white p-3 text-[11px] dark:border-slate-800 dark:bg-slate-900/60">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-medium text-slate-700 dark:text-slate-300">
                          Webhook Endpoint
                        </span>
                        <code className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-700 dark:bg-slate-800 dark:text-slate-300">
                          {waDetails.webhook_endpoint}
                        </code>
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {[
                          ["VERIFY_TOKEN", waDetails.has_verify_token],
                          ["ACCESS_TOKEN", waDetails.has_access_token],
                          ["PHONE_NUMBER_ID", waDetails.has_phone_number_id],
                          ["APP_SECRET (HMAC)", waDetails.has_app_secret],
                        ].map(([label, ok]) => (
                          <span
                            key={String(label)}
                            className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-medium ${
                              ok
                                ? "bg-emerald-500/12 text-emerald-700 dark:text-emerald-300"
                                : "bg-slate-100 text-slate-500 dark:bg-slate-800 dark:text-slate-400"
                            }`}
                          >
                            {ok ? (
                              <CheckCircle2 className="h-2.5 w-2.5" />
                            ) : (
                              <XCircle className="h-2.5 w-2.5" />
                            )}
                            {String(label)}
                          </span>
                        ))}
                      </div>
                      {waDetails.privacy_notice && (
                        <p className="flex items-start gap-1.5 text-[10px] text-slate-500 dark:text-slate-400">
                          <ShieldCheck className="mt-0.5 h-3 w-3 shrink-0 text-emerald-500" />
                          <span>{waDetails.privacy_notice}</span>
                        </p>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>

          {/* Sync history */}
          {runs.length > 0 && (
            <div className="rounded-xl border border-slate-200 p-3.5 dark:border-slate-800">
              <p className="mb-2 text-[10px] font-semibold uppercase tracking-wider text-slate-400 dark:text-slate-500">
                Recent Synchronization History
              </p>
              <ul className="divide-y divide-slate-100 text-[11px] dark:divide-slate-800/70">
                {runs.map((run) => (
                  <li key={run.id} className="flex items-center justify-between gap-2 py-1.5">
                    <div className="flex items-center gap-2 truncate">
                      <span
                        className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                          run.status === "success"
                            ? "bg-emerald-500"
                            : run.status === "failed"
                            ? "bg-rose-500"
                            : "bg-indigo-500"
                        }`}
                      />
                      <span className="font-medium capitalize text-slate-800 dark:text-slate-200">
                        {run.provider}
                      </span>
                      <span className="truncate text-slate-500 dark:text-slate-400">
                        {run.status === "failed"
                          ? run.error_message || "Failed"
                          : `${run.items_created} new, ${run.items_updated} updated, ${run.items_skipped} skipped`}
                      </span>
                    </div>
                    <span className="shrink-0 text-[10px] text-slate-400">
                      {formatRelativeTime(run.started_at)}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
