"use client";

import { useEffect, useRef } from "react";
import { Clipboard, Info, X } from "lucide-react";
import { References } from "@/components/MediaInput";
import type { Source } from "@/lib/api";

type Props = {
  projectId?: string;
  sources: Source[];
  sourceId?: string;
  original: string;
  range: [number, number] | null;
  onSelect: (source: Source) => void;
  onClose: () => void;
  onCopy: (text: string, label: string) => void;
};

export default function ProjectInformation({ projectId, sources, sourceId, original, range, onSelect, onClose, onCopy }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const source = sources.find(item => item.id === sourceId);
  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => { element?.close(); };
  }, []);
  useEffect(() => {
    if (range) dialog.current?.querySelector(".source-highlight")?.scrollIntoView({ block: "center" });
  }, [range, sourceId]);
  return <dialog ref={dialog} className="project-info-dialog" onCancel={onClose} onClick={event => { if (event.target === event.currentTarget) onClose(); }} aria-labelledby="project-info-title">
    <div className="project-info-content">
      <header><div><span className="project-info-kicker"><Info size={14} /> Project information</span><h2 id="project-info-title">Original sources</h2></div>
        <button className="icon-button" onClick={onClose} aria-label="Close project information"><X size={18} /></button></header>
      <p>Client statements are preserved as submitted. Select a source to inspect its attachments and text.</p>
      {sources.length > 1 && <label className="project-info-select">Source history
        <select value={sourceId ?? ""} onChange={event => { const selected = sources.find(item => item.id === event.target.value); if (selected) onSelect(selected); }}>
          {sources.map((item, index) => <option key={item.id} value={item.id}>{index === 0 ? "Original request" : "Additional source " + index} · {new Date(item.created_at).toLocaleString()}</option>)}
        </select></label>}
      {source && <div className="project-info-meta">{source.source_type.replaceAll("_", " ")} · {new Date(source.created_at).toLocaleString()}</div>}
      <References project={projectId} source={source} range={range} />
      <div className="source-document"><div className="source-document-top"><span>SOURCE TEXT</span><span>{original.length.toLocaleString()} characters</span></div>
        <pre>{range ? <><span>{Array.from(original).slice(0, range[0]).join("")}</span><mark className="source-highlight">{Array.from(original).slice(range[0], range[1]).join("")}</mark><span>{Array.from(original).slice(range[1]).join("")}</span></> : original || "No source text available."}</pre>
      </div>
      <footer><button className="secondary-button" disabled={!original} onClick={() => onCopy(original, "Source text")}><Clipboard size={14} /> Copy source</button><button className="secondary-button" onClick={onClose}>Close</button></footer>
    </div>
  </dialog>;
}
