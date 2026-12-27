import type { ReactNode } from "react";
import {
  CalendarDays,
  CheckSquare,
  Clock,
  CornerUpRight,
  MapPin,
  Paperclip,
  Square,
  Users,
} from "lucide-react";
import type { ConversationKind, Message, PlatformType } from "../types/inbox";
import { avatarColorClass, formatFullTimestamp, getInitials } from "../utils/format";
import { HighlightText } from "./SourceBadge";

interface MessageBubbleProps {
  message: Message;
  kind: ConversationKind;
  platform: PlatformType;
  searchQuery?: string;
}

function renderInlineMarkdown(text: string, searchQuery?: string): ReactNode {
  // Lightweight safe inline markdown for **bold** and `code` without raw HTML injection
  const tokens = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return tokens.map((token, idx) => {
    if (token.startsWith("**") && token.endsWith("**") && token.length > 4) {
      return (
        <strong key={idx} className="font-semibold text-slate-900 dark:text-white">
          <HighlightText text={token.slice(2, -2)} query={searchQuery} />
        </strong>
      );
    }
    if (token.startsWith("`") && token.endsWith("`") && token.length > 2) {
      return (
        <code
          key={idx}
          className="rounded bg-slate-200/70 px-1 py-0.5 font-mono text-[12px] text-slate-800 dark:bg-slate-800 dark:text-amber-200"
        >
          <HighlightText text={token.slice(1, -1)} query={searchQuery} />
        </code>
      );
    }
    return <HighlightText key={idx} text={token} query={searchQuery} />;
  });
}

export function MessageBubble({ message, kind, platform, searchQuery }: MessageBubbleProps) {
  const isOutbound = message.direction === "outbound";
  const attachments = Array.isArray(message.metadata?.attachments)
    ? (message.metadata.attachments as { name: string; size?: string }[])
    : [];
  const toList = Array.isArray(message.metadata?.to)
    ? (message.metadata.to as string[])
    : [];
  const isForwarded = Boolean(message.metadata?.forwarded);
  const eventCard = (message.metadata?.event_card ?? null) as {
    title?: string;
    date_label?: string;
    time_label?: string;
    location?: string;
    status?: string;
    organizer?: string;
  } | null;

  // Calendar event card view
  if (kind === "event" && eventCard) {
    const isCancelled = (eventCard.status || "").toLowerCase().includes("cancel");
    return (
      <article
        className={`overflow-hidden rounded-2xl border bg-white shadow-sm dark:bg-[#131c2e] ${
          isCancelled
            ? "border-rose-200 dark:border-rose-500/30"
            : "border-sky-200 dark:border-sky-500/25"
        }`}
      >
        <div
          className={`flex items-center justify-between border-b px-5 py-3 ${
            isCancelled
              ? "border-rose-100 bg-rose-50/70 dark:border-rose-500/20 dark:bg-rose-500/10"
              : "border-sky-100 bg-sky-50/70 dark:border-sky-500/15 dark:bg-sky-500/10"
          }`}
        >
          <div
            className={`flex items-center gap-2 text-xs font-semibold ${
              isCancelled
                ? "text-rose-700 dark:text-rose-300"
                : "text-sky-700 dark:text-sky-300"
            }`}
          >
            <CalendarDays className="h-4 w-4" />
            Calendar Event
          </div>
          {eventCard.status && (
            <span
              className={`rounded-full px-2.5 py-0.5 text-[10px] font-semibold ring-1 ${
                isCancelled
                  ? "bg-rose-100 text-rose-700 ring-rose-300 dark:bg-rose-500/20 dark:text-rose-200 dark:ring-rose-500/40"
                  : "bg-white text-sky-700 ring-sky-200 dark:bg-sky-500/15 dark:text-sky-200 dark:ring-sky-500/30"
              }`}
            >
              {eventCard.status}
            </span>
          )}
        </div>
        <div className="space-y-3 p-5">
          <h3
            className={`text-base font-semibold text-slate-900 dark:text-white ${
              isCancelled ? "line-through opacity-75" : ""
            }`}
          >
            <HighlightText text={eventCard.title || message.subject || "Event"} query={searchQuery} />
          </h3>
          <div className="grid gap-2 text-xs text-slate-600 sm:grid-cols-2 dark:text-slate-300">
            {eventCard.date_label && (
              <div className="flex items-center gap-2">
                <CalendarDays className="h-3.5 w-3.5 text-sky-500" />
                <span>{eventCard.date_label}</span>
              </div>
            )}
            {eventCard.time_label && (
              <div className="flex items-center gap-2">
                <Clock className="h-3.5 w-3.5 text-sky-500" />
                <span>{eventCard.time_label}</span>
              </div>
            )}
            {eventCard.location && (
              <div className="flex items-center gap-2">
                <MapPin className="h-3.5 w-3.5 text-sky-500" />
                <span>{eventCard.location}</span>
              </div>
            )}
            {eventCard.organizer && (
              <div className="flex items-center gap-2">
                <Users className="h-3.5 w-3.5 text-sky-500" />
                <span>Organizer: {eventCard.organizer}</span>
              </div>
            )}
          </div>
          <div className="border-t border-slate-100 pt-3 text-[13px] leading-relaxed whitespace-pre-wrap text-slate-700 dark:border-slate-800 dark:text-slate-300">
            <HighlightText text={message.body} query={searchQuery} />
          </div>
        </div>
      </article>
    );
  }

  // Email card layout
  if (kind === "email") {
    return (
      <article className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm dark:border-slate-800 dark:bg-[#131c2e]">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 px-5 py-3.5 dark:border-slate-800/80">
          <div className="flex items-center gap-3">
            <div
              className={`flex h-9 w-9 items-center justify-center rounded-full text-xs font-semibold ${avatarColorClass(
                message.sender_name
              )}`}
            >
              {getInitials(message.sender_name)}
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="text-[13px] font-semibold text-slate-900 dark:text-white">
                  {message.sender_name}
                </span>
                {isOutbound && (
                  <span className="rounded bg-indigo-500/12 px-1.5 py-0.5 text-[10px] font-medium text-indigo-600 dark:text-indigo-300">
                    Sent
                  </span>
                )}
              </div>
              <div className="text-[11px] text-slate-500 dark:text-slate-400">
                {message.sender_handle}
                {toList.length > 0 &&
                  ` → ${toList.slice(0, 2).join(", ")}${
                    toList.length > 2 ? ` +${toList.length - 2}` : ""
                  }`}
              </div>
            </div>
          </div>
          <span className="text-[11px] text-slate-400 dark:text-slate-500">
            {formatFullTimestamp(message.sent_at)}
          </span>
        </div>
        <div className="px-5 py-4 text-[13px] leading-relaxed whitespace-pre-wrap text-slate-700 dark:text-slate-200">
          <HighlightText text={message.body} query={searchQuery} />
        </div>
        {attachments.length > 0 && (
          <div className="flex flex-wrap gap-2 border-t border-slate-100 bg-slate-50/70 px-5 py-3 dark:border-slate-800/80 dark:bg-slate-900/50">
            {attachments.map((att, idx) => (
              <span
                key={idx}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-700 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200"
              >
                <Paperclip className="h-3 w-3 text-slate-400" />
                {att.name}
                {att.size && <span className="text-slate-400">({att.size})</span>}
              </span>
            ))}
          </div>
        )}
      </article>
    );
  }

  // Note document card layout (markdown-friendly: headings, bullets, checklists, bold, inline code)
  if (kind === "note") {
    const lines = message.body.split("\n");
    return (
      <article className="rounded-2xl border border-amber-200/80 bg-amber-50/40 p-5 dark:border-amber-500/20 dark:bg-[#161c26]">
        <div className="mb-3 flex items-center justify-between text-[11px] text-slate-500 dark:text-slate-400">
          <span className="font-medium text-amber-700 dark:text-amber-300">
            {message.sender_name}
          </span>
          <span>{formatFullTimestamp(message.sent_at)}</span>
        </div>
        <div className="space-y-1.5 text-[13px] leading-relaxed text-slate-800 dark:text-slate-200">
          {lines.map((line, i) => {
            const trimmed = line.trim();
            const checked = /^(?:-\s+)?\[x\]\s+/i.test(trimmed);
            const unchecked = /^(?:-\s+)?\[\s\]\s+/.test(trimmed);
            if (checked || unchecked) {
              const content = trimmed.replace(/^(?:-\s+)?\[[x ]\]\s+/i, "");
              return (
                <div key={i} className="flex items-start gap-2">
                  {checked ? (
                    <CheckSquare className="mt-0.5 h-4 w-4 shrink-0 text-emerald-500" />
                  ) : (
                    <Square className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
                  )}
                  <span className={checked ? "text-slate-500 line-through dark:text-slate-400" : ""}>
                    {renderInlineMarkdown(content, searchQuery)}
                  </span>
                </div>
              );
            }
            if (/^###\s+/.test(trimmed)) {
              return (
                <h4 key={i} className="pt-1 text-xs font-semibold uppercase tracking-wide text-slate-700 dark:text-slate-300">
                  {renderInlineMarkdown(trimmed.replace(/^###\s+/, ""), searchQuery)}
                </h4>
              );
            }
            if (/^##\s+/.test(trimmed)) {
              return (
                <h3 key={i} className="pt-1 text-sm font-semibold text-slate-900 dark:text-white">
                  {renderInlineMarkdown(trimmed.replace(/^##\s+/, ""), searchQuery)}
                </h3>
              );
            }
            if (/^#\s+/.test(trimmed)) {
              return (
                <h2 key={i} className="pt-1 text-base font-bold text-slate-900 dark:text-white">
                  {renderInlineMarkdown(trimmed.replace(/^#\s+/, ""), searchQuery)}
                </h2>
              );
            }
            if (/^[-*]\s+/.test(trimmed)) {
              return (
                <div key={i} className="flex items-start gap-2 pl-1">
                  <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-amber-500" />
                  <span>{renderInlineMarkdown(trimmed.replace(/^[-*]\s+/, ""), searchQuery)}</span>
                </div>
              );
            }
            if (!trimmed) return <div key={i} className="h-2" />;
            return <p key={i}>{renderInlineMarkdown(line, searchQuery)}</p>;
          })}
        </div>
      </article>
    );
  }

  // Chat bubble (WhatsApp / Telegram)
  return (
    <div className={`flex ${isOutbound ? "justify-end" : "justify-start"}`}>
      <div
        className={`max-w-[82%] rounded-2xl px-4 py-2.5 shadow-sm ${
          isOutbound
            ? "rounded-br-md bg-indigo-600 text-white"
            : "rounded-bl-md border border-slate-200 bg-white text-slate-800 dark:border-slate-800 dark:bg-[#151e30] dark:text-slate-100"
        }`}
      >
        {!isOutbound && (
          <div className="mb-1 flex items-center gap-2 text-[11px]">
            <span
              className={`font-semibold ${
                platform === "whatsapp"
                  ? "text-emerald-600 dark:text-emerald-400"
                  : "text-blue-600 dark:text-blue-400"
              }`}
            >
              {message.sender_name}
            </span>
            {isForwarded && (
              <span className="inline-flex items-center gap-0.5 rounded bg-slate-100 px-1.5 py-0.5 text-[9px] font-medium italic text-slate-500 dark:bg-slate-800 dark:text-slate-400">
                <CornerUpRight className="h-2.5 w-2.5" />
                Forwarded
              </span>
            )}
          </div>
        )}
        <p className="text-[13px] leading-relaxed whitespace-pre-wrap">
          <HighlightText text={message.body} query={searchQuery} />
        </p>
        <div
          className={`mt-1 text-right text-[10px] ${
            isOutbound ? "text-indigo-200" : "text-slate-400 dark:text-slate-500"
          }`}
        >
          {new Date(message.sent_at).toLocaleTimeString([], {
            hour: "2-digit",
            minute: "2-digit",
          })}
          {" · "}
          {new Date(message.sent_at).toLocaleDateString([], {
            day: "numeric",
            month: "short",
          })}
        </div>
      </div>
    </div>
  );
}
