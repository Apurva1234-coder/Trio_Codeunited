"use client";

import { useId } from "react";
import styles from "./FireRunner.module.css";

export default function FireRunner({ paused, complete }: { paused: boolean; complete: boolean }) {
  const id = useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const body = `fire-body-${id}`;
  const halo = `fire-halo-${id}`;
  const ground = `fire-ground-${id}`;
  return (
    <div className={`${styles.runner} ${paused ? styles.paused : ""} ${complete ? styles.complete : ""}`} aria-hidden="true">
      <svg viewBox="0 0 320 132" className={styles.art}>
        <defs>
          <linearGradient id={body} x1="0" y1="0" x2=".7" y2="1">
            <stop stopColor="#ffd387" /><stop offset=".44" stopColor="#ff8a36" /><stop offset="1" stopColor="#e64b1d" />
          </linearGradient>
          <radialGradient id={halo}>
            <stop stopColor="#ff782b" stopOpacity=".32" /><stop offset="1" stopColor="#ff5420" stopOpacity="0" />
          </radialGradient>
          <radialGradient id={ground}>
            <stop stopColor="#ff8841" stopOpacity=".52" /><stop offset="1" stopColor="#ff5420" stopOpacity="0" />
          </radialGradient>
        </defs>
        <ellipse cx="160" cy="67" rx="81" ry="63" fill={`url(#${halo})`} />
        <ellipse cx="160" cy="113" rx="112" ry="12" fill={`url(#${ground})`} />
        <path d="M57 113 H263" stroke="#ff8a47" strokeOpacity=".25" />
        <g className={styles.track} stroke="#ff9a58" strokeWidth="1.4" strokeLinecap="round">
          <path d="M28 117h12 M79 110h6 M111 119h11 M201 117h9 M244 110h8 M285 119h7" />
        </g>
        {[0, 1, 2, 3, 4].map(i => (
          <circle key={i} className={styles.ember} cx={123 - i * 8} cy={55 + i * 9}
            r={2.3 - i * .25} fill={i % 2 ? "#ff7040" : "#ffc078"} style={{ animationDelay: `${-i * .23}s` }} />
        ))}
        <g transform="translate(160 73)">
          <g className={styles.character}>
            <g transform="translate(-10 17)">
              <g className={styles.backLeg} fill="none" stroke="#ad411f" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round">
                <path d="M0 0 L-3 11 L-10 18 L-3 19" />
              </g>
            </g>
            <g transform="translate(9 17)">
              <g className={styles.frontLeg} fill="none" stroke="#ffad57" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round">
                <path d="M0 0 L3 11 L-2 19 L6 19" />
              </g>
            </g>
            <g transform="translate(-20 -1)">
              <g className={styles.backArm} fill="none" stroke="#e36527" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round">
                <path d="M0 0 L-8 9 L-15 4" />
              </g>
            </g>
            <g className={styles.flame}>
              <path d="M-22 12 C-33 0 -24 -19 -15 -25 C-16 -16 -12 -15 -9 -16 C-2 -25 -5 -35 2 -44 C1 -29 17 -25 19 -12 C23 -16 25 -20 24 -25 C36 -7 28 13 13 20 C1 26 -15 23 -22 12Z"
                fill={`url(#${body})`} stroke="#ffae58" strokeWidth="1.3" strokeLinejoin="round" />
              <path d="M-16 10 C-21 1 -15 -8 -9 -13 C-9 -4 -3 -5 1 -14 C11 -3 18 7 10 16 C3 23 -10 20 -16 10Z"
                fill="#ffd08a" fillOpacity=".5" />
              <g className={styles.eyes}>
                <ellipse cx="-5" cy="1" rx="4.5" ry="6" fill="#342019" />
                <ellipse cx="10" cy="0" rx="4.5" ry="6" fill="#342019" />
                <circle cx="-3.5" cy="-1.5" r="1.5" fill="#fff0d5" />
                <circle cx="11.5" cy="-2.5" r="1.5" fill="#fff0d5" />
              </g>
              <path d="M0 11 Q5 15 10 10" stroke="#7e351c" strokeWidth="2" fill="none" strokeLinecap="round" />
            </g>
            <g transform="translate(21 1)">
              <g className={styles.frontArm} fill="none" stroke="#ffab54" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round">
                <path d="M0 0 L8 9 L15 3" />
              </g>
            </g>
          </g>
        </g>
        <g className={styles.sparkles} fill="#ffd08b">
          <path d="M116 31l2 5 5 2-5 2-2 5-2-5-5-2 5-2Z" />
          <path d="M207 23l2 4 4 2-4 2-2 4-2-4-4-2 4-2Z" />
          <circle cx="223" cy="51" r="2" />
        </g>
      </svg>
    </div>
  );
}
