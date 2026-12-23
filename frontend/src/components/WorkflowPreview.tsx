"use client";

import dynamic from "next/dynamic";
import { Component, useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import styles from "./WorkflowPreview.module.css";

function WorkflowFallback() {
  return (
    <svg className="workflow-art" viewBox="0 0 460 258" fill="none">
      <g stroke="#d85c3a" strokeOpacity=".35">
        {[0, 1, 2].map(i => <ellipse key={i} cx="230" cy="129" rx={193 - i * 30} ry={91 - i * 17} transform="rotate(-16 230 129)" />)}
      </g>
      <g stroke="#e76840" strokeWidth="2">
        <path d="M133 94 Q166 95 190 132 M308 132 Q337 98 356 91" />
      </g>
      {[
        { x: 10, y: 57, w: 132, label: "INPUT", title: "Client Notes" },
        { x: 166, y: 111, w: 146, label: "VERIFIED", title: "Evidence" },
        { x: 328, y: 51, w: 122, label: "OUTPUT", title: "Brief" },
      ].map(card => (
        <g key={card.label} transform={`translate(${card.x} ${card.y}) skewY(-4)`}>
          <rect y="5" width={card.w} height="54" rx="9" fill="#20120f" stroke="#88432c" />
          <rect width={card.w} height="54" rx="9" fill="#2b1c18" stroke="#d76740" />
          <text x="12" y="20" fill="#ff9879" fontSize="10" fontWeight="700" fontFamily="system-ui">{card.label}</text>
          <text x="12" y="40" fill="#f9e9d5" fontSize="15" fontWeight="600" fontFamily="system-ui">{card.title}</text>
        </g>
      ))}
    </svg>
  );
}

const WorkflowScene = dynamic(() => import("./WorkflowScene"), { ssr: false, loading: WorkflowFallback });

class SceneBoundary extends Component<{ children: ReactNode; onError: () => void }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch() { this.props.onError(); }
  render() { return this.state.failed ? <WorkflowFallback /> : this.props.children; }
}

export default function WorkflowPreview() {
  const container = useRef<HTMLDivElement>(null);
  const pointer = useRef({ x: 0, y: 0 });
  const [available, setAvailable] = useState(false);
  const [visible, setVisible] = useState(true);
  const [reduced, setReduced] = useState(false);
  const unavailable = useCallback(() => setAvailable(false), []);

  useEffect(() => {
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => {
      setReduced(motion.matches);
      if (motion.matches) pointer.current = { x: 0, y: 0 };
    };
    update();
    motion.addEventListener("change", update);
    try {
      const canvas = document.createElement("canvas");
      const gl = canvas.getContext("webgl2");
      if (gl) {
        gl.getExtension("WEBGL_lose_context")?.loseContext();
        setAvailable(true);
      }
    } catch { /* The static illustration remains available. */ }
    const observer = typeof IntersectionObserver === "undefined" ? null : new IntersectionObserver(
      entries => setVisible(entries[0]?.isIntersecting ?? true)
    );
    if (container.current) observer?.observe(container.current);
    return () => {
      motion.removeEventListener("change", update);
      observer?.disconnect();
    };
  }, []);

  return (
    <div ref={container} className={`workflow-preview ${styles.preview}`} aria-hidden="true"
      onPointerMove={event => {
        if (reduced || (event.pointerType === "touch" && !event.buttons)) return;
        const rect = event.currentTarget.getBoundingClientRect();
        if (rect.width && rect.height) pointer.current = {
          x: Math.max(-1, Math.min(1, (event.clientX - rect.left) / rect.width * 2 - 1)),
          y: Math.max(-1, Math.min(1, (event.clientY - rect.top) / rect.height * 2 - 1)),
        };
      }}
      onPointerDown={event => {
        if (reduced) return;
        const rect = event.currentTarget.getBoundingClientRect();
        if (rect.width && rect.height) pointer.current = {
          x: (event.clientX - rect.left) / rect.width * 2 - 1,
          y: (event.clientY - rect.top) / rect.height * 2 - 1,
        };
      }}
      onPointerLeave={() => { pointer.current = { x: 0, y: 0 }; }}
      onPointerCancel={() => { pointer.current = { x: 0, y: 0 }; }}
      onPointerUp={event => { if (event.pointerType === "touch") pointer.current = { x: 0, y: 0 }; }}>
      {available ? (
        <SceneBoundary onError={unavailable}>
          <WorkflowScene pointer={pointer} visible={visible} reduced={reduced} onUnavailable={unavailable} />
        </SceneBoundary>
      ) : <WorkflowFallback />}
    </div>
  );
}
