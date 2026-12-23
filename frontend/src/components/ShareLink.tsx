"use client";

import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { Check, Clipboard, Mail, Share2, ShieldCheck, X } from "lucide-react";

const subscribeToShareSupport = () => () => {};
const hasNativeShare = () => typeof navigator.share === "function";
const noNativeShare = () => false;

export async function copyToClipboard(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // Browsers can deny clipboard access even on a secure origin.
  }
  const previous = document.activeElement;
  const field = document.createElement("textarea");
  field.value = text;
  field.setAttribute("readonly", "");
  field.style.cssText = "position:fixed;left:-9999px;top:0";
  document.body.appendChild(field);
  field.select();
  let copied = false;
  try { copied = document.execCommand("copy"); } catch { /* Allow manual copying. */ }
  field.remove();
  if (previous instanceof HTMLElement) previous.focus();
  return copied;
}

export default function ShareLink({ url, kind, onRevoke }: {
  url: string;
  kind: "questionnaire" | "approval";
  onRevoke: () => void;
}) {
  const field = useRef<HTMLInputElement>(null);
  const [feedback, setFeedback] = useState<"copied" | "manual" | "">("");
  const nativeShare = useSyncExternalStore(subscribeToShareSupport, hasNativeShare, noNativeShare);
  const purpose = kind === "questionnaire" ? "client questionnaire" : "scope review";
  const label = kind === "questionnaire" ? "Client questionnaire link" : "Client approval link";
  const subject = kind === "questionnaire" ? "Please review your project questions" : "Please review your project scope";
  const message = `Hello, please use this secure link to complete the ${purpose}:\n\n${url}`;
  const email = `mailto:?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(message)}`;

  useEffect(() => {
    if (feedback !== "copied") return;
    const timer = window.setTimeout(() => setFeedback(""), 3000);
    return () => window.clearTimeout(timer);
  }, [feedback]);

  async function copyLink() {
    if (await copyToClipboard(url)) setFeedback("copied");
    else {
      setFeedback("manual");
      field.current?.focus();
      field.current?.select();
    }
  }

  async function shareLink() {
    try { await navigator.share({ title: subject, text: `Please complete the ${purpose}.`, url }); }
    catch (error) {
      if (!(error instanceof DOMException && error.name === "AbortError")) {
        setFeedback("manual");
        field.current?.focus();
        field.current?.select();
      }
    }
  }

  return <section className="share-panel" aria-label={label}>
    <div className="share-panel-heading">
      <span className="share-panel-icon"><ShieldCheck size={19} /></span>
      <div><strong>Share your {purpose}</strong><p>Copy the secure link or open an email to send it.</p></div>
    </div>
    <div className="share-panel-controls">
      <input ref={field} aria-label={label} readOnly value={url}
        onFocus={event => event.currentTarget.select()} onClick={event => event.currentTarget.select()} />
      <button type="button" className="share-copy" onClick={copyLink}>
        {feedback === "copied" ? <Check size={16} /> : <Clipboard size={16} />}
        {feedback === "copied" ? "Copied" : "Copy link"}
      </button>
      {nativeShare && <button type="button" className="share-action" onClick={shareLink}><Share2 size={16} />Share</button>}
      <a className="share-action" href={email}><Mail size={16} />Email link</a>
    </div>
    <div className="share-panel-footer">
      <span role="status">{feedback === "copied" ? "Link copied to clipboard." : feedback === "manual" ? "Select and copy the link above to share it." : "Anyone with this link can access this review."}</span>
      <button type="button" className="share-revoke" onClick={onRevoke}><X size={14} />Revoke link</button>
    </div>
  </section>;
}
