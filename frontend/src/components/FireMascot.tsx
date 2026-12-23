"use client";

import dynamic from "next/dynamic";
import { Component, useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import type { AnalysisStage } from "./AnalysisCompanion";
import FireRunner from "./FireRunner";
import styles from "./FireMascot.module.css";

const FireScene = dynamic(() => import("./FireScene"), { ssr: false, loading: () => null });

class MascotBoundary extends Component<{ children: ReactNode; onError: () => void }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch() { this.props.onError(); }
  render() { return this.state.failed ? null : this.props.children; }
}

const waiting = [
  "Let's understand your idea!",
  "I'm working on your brief.",
  "Let's uncover the requirements in your request.",
  "Thank you for giving me a little time.",
];
const longer = [
  "This is taking a little longer than expected.",
  "I'm still analyzing your request. Thanks for waiting!",
  "Good things take a little time.",
];
const discovery = [
  "I'm exploring the open decisions.",
  "I'm reviewing the questions for your brief.",
];

export default function FireMascot({ stage, elapsed, paused }: {
  stage: AnalysisStage; elapsed: number; paused: boolean;
}) {
  const [index, setIndex] = useState(0);
  const [supported, setSupported] = useState(false);
  const [ready, setReady] = useState(false);
  const [visible, setVisible] = useState(true);
  const [reduced, setReduced] = useState(false);
  const [failed, setFailed] = useState(false);
  const element = useRef<HTMLDivElement>(null);
  const fail = useCallback(() => { setFailed(true); setReady(false); }, []);
  const onReady = useCallback(() => setReady(true), []);

  useEffect(() => {
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setReduced(motion.matches);
    update();
    motion.addEventListener("change", update);
    try {
      const gl = document.createElement("canvas").getContext("webgl2");
      if (gl) {
        gl.getExtension("WEBGL_lose_context")?.loseContext();
        setSupported(true);
      }
    } catch { /* Keep the illustrated fallback. */ }
    const observer = typeof IntersectionObserver === "undefined" ? null : new IntersectionObserver(
      entries => setVisible(entries[0]?.isIntersecting ?? true)
    );
    if (element.current) observer?.observe(element.current);
    return () => { motion.removeEventListener("change", update); observer?.disconnect(); };
  }, [element]);

  useEffect(() => {
    if (paused || stage === "complete" || stage === "finishing") return;
    const timer = window.setInterval(() => setIndex(value => value + 1), 7000);
    return () => window.clearInterval(timer);
  }, [paused, stage]);

  const messages = elapsed >= 30 ? longer : waiting;
  const message = stage === "complete" ? "We made it! Your brief is ready."
    : stage === "finishing" ? "Almost there!"
    : stage === "preparing" || stage === "extracting" ? "Let's get your source ready!"
    : stage === "discovery" && elapsed < 30 ? discovery[index % discovery.length]
    : messages[index % messages.length];
  const useScene = supported && !reduced && !failed;

  return (
    <div ref={element} className={`${styles.stage} ${paused ? styles.paused : ""}`}>
      <div className={styles.character}>
        {(!useScene || !ready) && <div className={styles.fallback}><FireRunner paused={paused} complete={stage === "complete"} /></div>}
        {useScene && <div className={styles.scene}>
          <MascotBoundary onError={fail}>
            <FireScene paused={paused} visible={visible} complete={stage === "complete"} onReady={onReady} onUnavailable={fail} />
          </MascotBoundary>
        </div>}
      </div>
      <div className={`${styles.bubble} ${stage === "complete" ? styles.success : ""}`} aria-hidden="true">
        <span key={message} className={styles.message}>{message}</span>
      </div>
    </div>
  );
}
