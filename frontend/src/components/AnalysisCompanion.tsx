"use client";

import { useEffect, useRef, useState } from "react";
import { BookOpenText, FileText, Pause, Play, ScanSearch, Sparkles } from "lucide-react";
import FireMascot from "./FireMascot";

export type AnalysisStage = "preparing" | "extracting" | "analyzing" | "discovery" | "finishing" | "complete";

const stages: Record<AnalysisStage, string> = {
  preparing: "Preparing your project",
  extracting: "Extracting attachments for review",
  analyzing: "Gemini is analyzing your request",
  discovery: "Gemini is exploring open decisions",
  finishing: "Loading the reviewed project",
  complete: "Your brief is ready to review",
};

const views = [
  { title: "Source", icon: FileText, description: "Your original wording is kept with the project so you can revisit it later." },
  { title: "Evidence", icon: ScanSearch, description: "Quoted claims are checked against the source. Unresolved decisions remain open for review." },
  { title: "Brief", icon: BookOpenText, description: "The reviewed results are organized into requirements, architecture and clarification questions." },
];

export default function AnalysisCompanion({ stage, source, attachmentCount }: {
  stage: AnalysisStage;
  source: string;
  attachmentCount: number;
}) {
  const [preview, setPreview] = useState<{ stage: AnalysisStage; index: number } | null>(null);
  const [paused, setPaused] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const panel = useRef<HTMLElement>(null);

  useEffect(() => {
    if (panel.current && panel.current.getBoundingClientRect().bottom > window.innerHeight) {
      panel.current.scrollIntoView({ block: "nearest" });
    }
    const started = Date.now();
    const timer = window.setInterval(() => setElapsed(Math.floor((Date.now() - started) / 1000)), 1000);
    return () => window.clearInterval(timer);
  }, []);

  const excerpt = source.trim().replace(/\s+/g, " ");
  // The analysis request covers several server steps without reporting each one.
  const currentStep = stage === "preparing" || stage === "extracting" ? 0
    : stage === "finishing" || stage === "complete" ? 2 : null;
  const selected = preview?.stage === stage ? preview.index : (currentStep ?? 1);
  const ViewIcon = views[selected].icon;
  return <section ref={panel} className={`analysis-companion ${paused ? "animation-paused" : ""} ${stage === "complete" ? "is-complete" : ""}`} aria-label="Analysis activity">
    <div className="companion-heading">
      <span className="companion-mark"><Sparkles size={20} /></span>
      <div><span className="companion-kicker">{stage === "complete" ? "ANALYSIS COMPLETE" : "ANALYSIS IN PROGRESS"}</span><h2 role="status">{stages[stage]}</h2></div>
      <span className="companion-time" aria-label={`Elapsed time ${elapsed} seconds`}>{Math.floor(elapsed / 60)}:{String(elapsed % 60).padStart(2, "0")}</span>
    </div>
    <FireMascot paused={paused} stage={stage} elapsed={elapsed} />
    <div className="companion-path" aria-label="Explore how the analysis works">
      {views.map(({title, icon: Icon}, index) => <button key={title} type="button"
        className={selected === index ? "companion-step selected" : "companion-step"}
        data-progress={stage === "complete" || (currentStep !== null && index < currentStep) ? "done" : index === currentStep ? "active" : "pending"}
        aria-current={index === currentStep ? "step" : undefined}
        aria-pressed={selected === index} onClick={() => setPreview({ stage, index })}>
        <span className="companion-step-icon"><Icon size={19} /></span><span>{title}</span>
      </button>)}
    </div>
    <div className="companion-preview">
      <ViewIcon size={19} />
      <div><strong>{views[selected].title} preview</strong>
        <p>{selected === 0 && excerpt
          ? `“${excerpt.slice(0, 180)}${excerpt.length > 180 ? "…" : ""}”`
          : selected === 0 && attachmentCount ? `${attachmentCount} attachment${attachmentCount === 1 ? "" : "s"} selected for review.`
          : views[selected].description}</p>
      </div>
    </div>
    <div className="companion-footer">
      <span>{stage === "complete" ? "Opening your reviewed results."
        : elapsed >= 20 ? "Large requests can take a little longer. Your analysis is still running."
        : "Explore the steps while your request runs."}</span>
      <button type="button" onClick={() => setPaused(value => !value)}>
        {paused ? <Play size={14} /> : <Pause size={14} />}{paused ? "Resume animation" : "Pause animation"}
      </button>
    </div>
  </section>;
}
