"use client";

import { useCallback, useEffect, useState, type Dispatch, type SetStateAction } from "react";
import { CloudUpload } from "lucide-react";
import { fetchProtectedUpload, originalUrl, previewUrl, sendFile, uploadPolicy, uploadStatus, type MediaLocation, type Source, type Upload } from "@/lib/api";

export type Attachment = Partial<Upload> & { file: File; status: string; playback?: string; originals?: string[] };
type Change = Dispatch<SetStateAction<Attachment[]>>;
const fallback = ".pdf,.png,.jpg,.jpeg,.webp,.mp3,.wav,.wave,.m4a,.m4b,.aac,.adts,.ogg,.oga,.opus,.amr,.awb,.flac,.wma,.aiff,.aif,.aifc,.3gp,.3g2,.3ga,.webm,.weba,.mp4,.mov,.caf,.mka,.mkv,.au,.snd,.wv,.ac3,.eac3,.mp2,.tta";

export function selected(files: Attachment[]) {
  return files.flatMap(item => item.parts?.flatMap((part, index) =>
    part.kind === "interpretation" || !part.text.trim() || (part.uncertain && !part.verified) ? [] :
      [{ upload_id: item.id!, index, text: part.text.trim(), verified: part.verified }]) ?? []);
}

export async function prepare(project: string, files: Attachment[], change: Change) {
  const policy = await uploadPolicy();
  for (const item of files) {
    if (item.parts) continue;
    const update = (patch: Partial<Attachment>) => change(current =>
      current.map(row => row.file === item.file ? { ...row, ...patch } : row));
    try {
      update({error: undefined, status: "Uploading", playback: undefined});
      let job = await sendFile(project, item.file, status => update({status}), policy.storage_mode);
      const deadline = Date.now() + 30 * 60 * 1000;
      while (!job.parts && !job.error) {
        if (Date.now() > deadline) throw new Error("Processing timed out. Retry with a smaller file.");
        update({status: job.status});
        await new Promise(resolve => setTimeout(resolve, 1200));
        job = await uploadStatus(project, job.id);
      }
      update({...job, originals: job.parts?.map(part => part.text),
        playback: job.preview ? previewUrl(project, job.id) : undefined});
    } catch (error) {
      update({status: "failed", error: error instanceof Error ? error.message : "Upload failed"});
    }
  }
}

function locationLabel(part: MediaLocation) {
  const label = part.kind === "interpretation" ? "AI interpretation · excluded from evidence" :
    part.kind.toUpperCase() + (part.speaker ? " · " + part.speaker + " (clip at " + part.clip_start_s + " s)" : "");
  if (part.page) return label + " · page " + part.page;
  if (part.start_s === undefined) return label;
  return label + " · " + part.start_s + (part.end_s === undefined ? "" : "–" + part.end_s) + " s";
}

function Preview({item}: {item: Attachment}) {
  const {file, playback, media_type: mediaType} = item;
  const [failed, setFailed] = useState(false);
  const [remotePlayback, setRemotePlayback] = useState("");
  const [remoteError, setRemoteError] = useState("");
  const attach = useCallback((node: HTMLElement | null) => {
    if (!node) return;
    const url = URL.createObjectURL(new Blob([file], {type: /\.pdf$/i.test(file.name) ? "application/pdf" : file.type}));
    if (node instanceof HTMLMediaElement) node.src = url;
    else if (node instanceof HTMLAnchorElement) node.href = url;
    else node.style.backgroundImage = "url(" + url + ")";
    return () => URL.revokeObjectURL(url);
  }, [file]);
  useEffect(() => {
    if (!failed || !playback) return;
    let active = true;
    let objectUrl = "";
    setRemoteError("");
    void fetchProtectedUpload(playback).then(blob => {
      objectUrl = URL.createObjectURL(blob);
      if (active) setRemotePlayback(objectUrl);
      else URL.revokeObjectURL(objectUrl);
    }).catch(reason => { if (active) setRemoteError(reason instanceof Error ? reason.message : "Preview unavailable."); });
    return () => { active = false; if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [failed, playback]);
  if (/\.(png|jpe?g|webp)$/i.test(file.name)) return <div ref={attach} role="img" aria-label={file.name} style={{background: "center / contain no-repeat", height: 140}} />;
  if (/\.pdf$/i.test(file.name)) return <a ref={attach} target="_blank" rel="noopener noreferrer">Preview PDF</a>;
  if (failed) return playback ? <>
    <small>Converted WAV preview · first minute</small>
    {remotePlayback ? <audio key={remotePlayback} src={remotePlayback} controls style={{width:"100%"}} /> : <small>{remoteError || "Loading protected preview…"}</small>}
  </> : <small>Browser playback unavailable. You can still extract and review this file.</small>;
  if (mediaType === "video" || (!mediaType && !file.type.startsWith("audio/") && /\.(mp4|webm|mov|mkv|3gp|3g2)$/i.test(file.name))) {
    return <video ref={attach} controls onError={() => setFailed(true)} width="100%" />;
  }
  return <audio ref={attach} controls onError={() => setFailed(true)} style={{width:"100%"}} />;
}

export function MediaInput({files, change, busy}: {files: Attachment[]; change: Change; busy: boolean}) {
  const [error, setError] = useState("");
  const [dragging, setDragging] = useState(false);
  const [policy, setPolicy] = useState<Awaited<ReturnType<typeof uploadPolicy>>>();
  useEffect(() => {
    void uploadPolicy().then(setPolicy).catch(() => undefined);
  }, []);
  const accept = policy?.extensions.map(extension => "." + extension).join(",") ?? fallback;
  const limit = policy?.max_bytes ?? 100 * 1024 ** 2;
  function edit(item: Attachment, index: number, patch: {text?: string; verified?: boolean}) {
    change(files.map(row => row !== item ? row : {...row,
      parts: row.parts?.map((part, position) => position === index ? {...part, ...patch} : part)}));
  }
  function add(list: FileList) {
    if (busy) return;
    const next = [...files];
    const errors = [];
    for (const file of Array.from(list)) {
      const suffix = file.name.slice(file.name.lastIndexOf(".")).toLowerCase();
      if (!accept.split(",").includes(suffix)) errors.push(file.name + " — unsupported format. Check the extension.");
      else if (!file.size) errors.push(file.name + " — empty file.");
      else if (file.size > limit) errors.push(file.name + " — exceeds " + limit / 1024 ** 2 + " MiB.");
      else if (next.length >= 10) errors.push(file.name + " — only 10 files per analysis.");
      else if (!next.some(row => row.file.name === file.name && row.file.size === file.size && row.file.lastModified === file.lastModified)) {
        next.push({file, status: "Waiting for extraction"});
      }
    }
    change(next);
    setError(errors.join(" "));
  }
  return <fieldset disabled={busy} className="media-input">
    <label className={dragging ? "media-dropzone dragging" : "media-dropzone"}
      onDragOver={event => { event.preventDefault(); if (!busy) setDragging(true); }}
      onDragLeave={event => { if (!(event.relatedTarget instanceof Node) || !event.currentTarget.contains(event.relatedTarget)) setDragging(false); }}
      onDrop={event => { event.preventDefault(); setDragging(false); add(event.dataTransfer.files); }}>
      <span className="media-drop-heading"><span className="media-drop-icon"><CloudUpload size={20} /></span>
        <span><strong>Choose files</strong> or drag and drop</span></span>
      <input className="sr-only" type="file" multiple accept={accept} onChange={event => { if (event.target.files) add(event.target.files); event.target.value = ""; }} />
      <small>PDF, images, video and voice notes including OGG, Opus, M4A, MP3 and WAV · 10 files · {limit / 1024 ** 2} MiB each · {(policy?.max_seconds ?? 1800) / 60} min per recording. Extraction saves originals and sends media to Gemini.</small>
    </label>
    <details><summary>Supported file extensions</summary>{accept.split(",").join(", ")}</details>
    {error && <p role="alert">{error}</p>}
    {files.length > 0 && <small>Review and correct excerpts before analysis. Clear text to omit it. Removing a file from this list leaves uploaded originals stored.</small>}
    {files.map(item => <article key={item.file.name + item.file.lastModified + item.file.size}>
      <strong>{item.file.name}</strong>
      <button type="button" className="secondary-button" onClick={() => change(files.filter(row => row !== item))}>Remove</button>
      <Preview item={item} />
      <span role="status">{item.error ?? item.status}{item.codec && " · " + item.codec}</span>
      {item.mime_mismatch && <small>Browser type differs from the recording. Using the decoded {item.media_type} stream.</small>}
      {item.parts?.map((part, index) => part.kind === "interpretation" ?
        <p key={index}><strong>{locationLabel(part)}</strong><br />{part.text}</p> :
        <div key={index}>
          <label>{locationLabel(part)}
            <textarea value={part.text} onChange={event => edit(item, index, {text: event.target.value, verified: undefined})} />
          </label>
          {part.text !== item.originals?.[index] && <details><summary>Corrected · show original extraction</summary>{item.originals?.[index]}</details>}
          {part.uncertain && <label>
            <input type="checkbox" checked={!!part.verified} onChange={event => edit(item, index, {verified: event.target.checked})} />
            Uncertain speech · excluded unless you verify it against the recording
          </label>}
        </div>)}
    </article>)}
  </fieldset>;
}

export function References({source, project, range}: {source?: Source; project?: string; range: [number, number] | null}) {
  const [error, setError] = useState("");
  return <div className="media-refs">{source?.media_refs?.filter(ref => !range || (ref.start < range[1] && ref.end > range[0])).map((ref, index) =>
    <a key={index} href={originalUrl(project!, ref.upload_id)} onClick={event => {
      event.preventDefault(); setError("");
      void fetchProtectedUpload(originalUrl(project!, ref.upload_id)).then(content => {
        const objectUrl = URL.createObjectURL(content);
        const link = document.createElement("a");
        link.href = objectUrl;
        link.download = ref.filename;
        link.click();
        window.setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000);
      }).catch(reason => setError(reason instanceof Error ? reason.message : "Unable to download this upload."));
    }}>{ref.filename} · {locationLabel(ref)}{ref.edited && " · corrected"} ↓</a>)}{error && <p role="alert">{error}</p>}</div>;
}
