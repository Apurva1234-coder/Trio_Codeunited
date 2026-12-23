"use client";

import { useEffect, useRef } from "react";
import { createFluidRenderer, type FluidInput } from "./fluidRenderer";

export default function InteractiveFluidBackground() {
  const host = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const ripple = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const element = host.current, surface = canvas.current;
    if (!element || !surface) return;
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    let stop: (() => void) | undefined;
    let rippleAnimation: Animation | undefined;
    let hideGlow = 0;
    function fallbackPointer(event: PointerEvent) {
      if (!element || element.dataset.mode !== "fallback" || motion.matches) return;
      const rect = element.getBoundingClientRect();
      const x = event.clientX-rect.left, y = event.clientY-rect.top;
      if (x < 0 || y < 0 || x > rect.width || y > rect.height) return;
      element.style.setProperty("--fluid-x", x+"px");
      element.style.setProperty("--fluid-y", y+"px");
      element.dataset.pointer = "active";
      window.clearTimeout(hideGlow);
      hideGlow = window.setTimeout(() => { delete element.dataset.pointer; }, 450);
      if (event.type === "pointerdown" && ripple.current) {
        rippleAnimation?.cancel();
        rippleAnimation = ripple.current.animate([
          { transform: "translate(-50%, -50%) scale(.15)", opacity: .7 },
          { transform: "translate(-50%, -50%) scale(2.8)", opacity: 0 },
        ], { duration: 1000, easing: "ease-out" });
      }
    }

    function start() {
      stop?.(); stop = undefined;
      if (!element || !surface) return;
      element.dataset.mode = "fallback";
      const memory = (navigator as Navigator & { deviceMemory?: number }).deviceMemory;
      if (motion.matches || navigator.hardwareConcurrency <= 2 || (memory !== undefined && memory <= 2)) return;
      const gl = surface.getContext("webgl2", {
        alpha: false, antialias: false, depth: false, stencil: false, powerPreference: "low-power",
      });
      if (!gl) return;
      const debugInfo = gl.getExtension("WEBGL_debug_renderer_info");
      if (debugInfo && /swiftshader|llvmpipe|software rasterizer|softpipe/i.test(String(gl.getParameter(debugInfo.UNMASKED_RENDERER_WEBGL)))) return;
      let renderer: ReturnType<typeof createFluidRenderer>;
      try { renderer = createFluidRenderer(gl); } catch { return; }
      let raf = 0, last = 0, elapsed = 0, frameCount = 0, slowFrames = 0;
      let scale = Math.min(window.devicePixelRatio || 1, 1.25);
      let interval = 1000 / 60, aspect = 1, stopped = false;
      const inputs: FluidInput[] = [];
      let previous: {x: number; y: number; id: number} | null = null;
      function resize() {
        if (!surface) return;
        const rect = surface.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        aspect = rect.width / rect.height;
        const pixelScale = Math.min(scale, Math.sqrt(900000 / (rect.width * rect.height)));
        const width = Math.max(1, Math.round(rect.width * pixelScale));
        const height = Math.max(1, Math.round(rect.height * pixelScale));
        if (surface.width !== width) surface.width = width;
        if (surface.height !== height) surface.height = height;
        renderer.resize(aspect);
      }
      function pointer(event: PointerEvent) {
        if (!surface || (event.pointerType === "touch" && event.type === "pointermove" && !event.buttons)) return;
        const rect = surface.getBoundingClientRect();
        const x = (event.clientX-rect.left)/rect.width, y = 1-(event.clientY-rect.top)/rect.height;
        if (x < 0 || x > 1 || y < 0 || y > 1 || !Number.isFinite(x+y)) { previous = null; return; }
        const tap = event.type === "pointerdown";
        const prev = previous?.id === event.pointerId ? previous : null;
        if (tap || prev) {
          const dx = tap ? 0 : x-(prev?.x ?? x), dy = tap ? 0 : y-(prev?.y ?? y);
          const magnitude = Math.hypot(dx*aspect,dy);
          if (tap || magnitude > .001) {
            const strength = Math.min(6, .4/Math.max(magnitude,.001));
            inputs.push({x,y,previousX: tap ? x : prev?.x ?? x,previousY: tap ? y : prev?.y ?? y,
              dx: dx*strength,dy: dy*strength,tap});
            if (inputs.length > 4) inputs.shift();
          }
        }
        previous = {x,y,id:event.pointerId};
      }
      function clearPointer() { previous = null; }
      function tick(now: number) {
        if (stopped || document.hidden) { raf = 0; last = 0; return; }
        if (!last || now-last >= interval-1) {
          const delta = last ? now-last : 16.7;
          last = now;
          const dt = Math.min(delta/1000,.05);
          elapsed += dt;
          frameCount++;
          if (delta > interval*1.45) slowFrames++;
          if (frameCount >= 90) {
            if (slowFrames > 30) { scale = Math.max(.45,scale*.75); interval = 1000/30; resize(); }
            frameCount = 0; slowFrames = 0;
          }
          try {
            renderer.frame(dt,elapsed,aspect,inputs.splice(0));
            if (element) element.dataset.mode = "webgl";
          } catch { fail(); return; }
        }
        raf = window.requestAnimationFrame(tick);
      }
      function visibility() {
        if (document.hidden) { window.cancelAnimationFrame(raf); raf = 0; last = 0; inputs.length = 0; }
        else if (!raf && !stopped) raf = window.requestAnimationFrame(tick);
      }
      function fail() {
        if (element) element.dataset.mode = "fallback";
        cleanup();
      }
      function cleanup() {
        if (stopped) return;
        stopped = true;
        window.cancelAnimationFrame(raf);
        window.removeEventListener("resize", handleResize);
        window.removeEventListener("pointermove", pointer);
        window.removeEventListener("pointerdown", pointer);
        window.removeEventListener("pointerup", clearPointer);
        window.removeEventListener("pointercancel", clearPointer);
        document.removeEventListener("visibilitychange", visibility);
        surface?.removeEventListener("webglcontextlost", fail);
        renderer.dispose();
      }
      try { resize(); } catch { renderer.dispose(); return; }
      function handleResize() { try { resize(); } catch { fail(); } }
      window.addEventListener("resize", handleResize);
      window.addEventListener("pointermove", pointer, {passive:true});
      window.addEventListener("pointerdown", pointer, {passive:true});
      window.addEventListener("pointerup", clearPointer, {passive:true});
      window.addEventListener("pointercancel", clearPointer, {passive:true});
      document.addEventListener("visibilitychange", visibility);
      surface.addEventListener("webglcontextlost", fail);
      if (!document.hidden) raf = window.requestAnimationFrame(tick);
      stop = cleanup;
    }
    start();
    motion.addEventListener("change", start);
    window.addEventListener("pointermove", fallbackPointer, {passive:true});
    window.addEventListener("pointerdown", fallbackPointer, {passive:true});
    return () => {
      motion.removeEventListener("change", start); stop?.();
      window.removeEventListener("pointermove", fallbackPointer);
      window.removeEventListener("pointerdown", fallbackPointer);
      window.clearTimeout(hideGlow); rippleAnimation?.cancel();
    };
  }, []);

  return <div ref={host} className="interactive-fluid" data-mode="fallback" aria-hidden="true">
    <canvas ref={canvas} />
    <div className="fluid-fallback-glow" />
    <div className="fluid-fallback-ripple" ref={ripple} />
  </div>;
}
