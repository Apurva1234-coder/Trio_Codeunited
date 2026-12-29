"use client";

import { useId } from "react";
import styles from "./VisualPreference.module.css";

// Each miniature uses a different page composition so the choice is visible
// through layout, typography and colour as well as its caption.
export function WebsitePreview({ variant }: { variant: number }) {
  const id = useId().replace(/:/g, "");
  return <svg className={styles.sitePreview} viewBox="0 0 320 174" aria-hidden="true">
    <defs>
      <linearGradient id={id + "sky"} x2="1" y2="1"><stop stopColor="#e2edf3" /><stop offset="1" stopColor="#89aabd" /></linearGradient>
      <linearGradient id={id + "room"} x2="1" y2="1"><stop stopColor="#e6cbb1" /><stop offset="1" stopColor="#987358" /></linearGradient>
      <linearGradient id={id + "night"} x2="0" y2="1"><stop stopColor="#101927" /><stop offset="1" stopColor="#657985" /></linearGradient>
    </defs>
    {variant === 0 && <g fontFamily="Arial, sans-serif" fill="#202a30">
      <rect width="320" height="174" fill="#f5f5f1" />
      <text x="14" y="19" fontSize="12" fontWeight="bold">Arco</text>
      <text x="215" y="18" fontSize="6">Projects　 About　 Contact</text>
      <path d="M14 28H306" stroke="#d6d9d6" />
      <text x="14" y="58" fontSize="19">Modern living</text>
      <text x="14" y="77" fontSize="19">spaces</text>
      <rect x="14" y="91" width="66" height="17" rx="2" fill="#273940" />
      <text x="22" y="102" fontSize="7" fill="white">View projects</text>
      <rect x="119" y="37" width="187" height="124" rx="2" fill={`url(#${id}sky)`} />
      <path d="M119 119L213 65 306 46V161H119Z" fill="#d7d5cc" />
      <path d="M127 121L214 79 306 61V73L215 91 127 137Z" fill="#faf7ec" />
      <path d="M144 137L211 101V148L144 161Z M223 98L294 80V133L223 151Z" fill="#536d78" />
      <path d="M162 128V156 M185 115V151 M245 93V145 M270 87V138" stroke="#acbdbd" strokeWidth="3" />
    </g>}
    {variant === 1 && <g fontFamily="Arial, sans-serif">
      <rect width="320" height="174" fill="#e8eef5" />
      <rect width="320" height="27" fill="#173b65" />
      <text x="14" y="18" fontSize="12" fontWeight="bold" fill="#fff">Northstar</text>
      <text x="213" y="17" fontSize="6" fill="#dbeafe">Solutions　 Reports　 Login</text>
      <text x="14" y="50" fontSize="8" fontWeight="bold" fill="#32669c">BUSINESS OVERVIEW</text>
      <text x="14" y="72" fontSize="19" fontWeight="bold" fill="#173b65">Performance at a glance</text>
      {[0, 1, 2].map((n) => <g key={n}>
        <rect x={14+n*100} y="85" width="92" height="72" rx="5" fill="#fff" />
        <rect x={23+n*100} y="95" width="44" height="4" rx="2" fill="#a7bbd2" />
        <text x={23+n*100} y="114" fontSize="13" fontWeight="bold" fill="#24568b">{["84%", "1.2k", "32"][n]}</text>
        {[10, 16, 12, 22, 18].map((h, i) => <rect key={i} x={23+n*100+i*13} y={149-h} width="8" height={h} rx="2" fill="#76a5d4" />)}
      </g>)}
    </g>}
    {variant === 2 && <g>
      <rect width="320" height="174" fill={`url(#${id}room)`} />
      <path d="M204 174V57Q204 22 247 22Q290 22 290 57V174" fill="#d9bea4" />
      <path d="M216 174V64Q216 37 247 37Q278 37 278 64V174" fill="#b08e73" />
      <rect x="207" y="126" width="103" height="33" rx="13" fill="#ead9c2" />
      <path d="M275 122Q262 103 275 96Q289 105 280 122Z" fill="#715440" />
      <path d="M277 100L268 78 M277 100L289 75" stroke="#715440" strokeWidth="2" />
      <rect x="10" y="9" width="188" height="155" rx="2" fill="#f4e9dc" />
      <g fontFamily="Georgia, serif" fill="#513a2d" textAnchor="middle">
        <text x="104" y="28" fontSize="11" letterSpacing="3">MAISON</text>
        <path d="M72 37H136" stroke="#ad8b72" />
        <text x="104" y="70" fontSize="22">Timeless</text>
        <text x="104" y="94" fontSize="22" fontStyle="italic">interiors</text>
        <text x="104" y="115" fontSize="7" letterSpacing="1">A COLLECTION</text>
        <path d="M78 132H130" stroke="#79543a" />
        <text x="104" y="145" fontSize="8">Explore →</text>
      </g>
    </g>}
    {variant === 3 && <g fontFamily="Arial Black, Arial, sans-serif">
      <rect width="320" height="174" fill="#f3d9e6" />
      <path d="M190 0H320V174H142Z" fill="#f6b236" />
      <path d="M251 0H320V119L214 174H168Z" fill="#e95087" />
      <circle cx="260" cy="72" r="38" fill="#35aaae" />
      <path d="M205 174L224 105 267 119 290 174Z" fill="#6b42a1" />
      <path d="M276 146L320 122V174H290Z" fill="#35aaae" />
      <text x="13" y="20" fontSize="10" fontWeight="bold" fill="#292035">STUDIO VELA / 03</text>
      <g fontSize="26" fontWeight="900" fill="#292035">
        <text x="12" y="57">Creative</text><text x="12" y="83">ideas</text><text x="12" y="109">in colour.</text>
      </g>
      <rect x="14" y="126" width="74" height="22" rx="11" fill="#292035" />
      <text x="25" y="140" fontSize="8" fill="#fff">See work →</text>
    </g>}
    {variant === 4 && <g>
      <rect width="320" height="174" fill={`url(#${id}night)`} />
      <path d="M0 151L67 111 109 133 183 68 211 92 250 42 320 112V174H0Z" fill="#34414c" />
      <path d="M132 140L183 68 201 90 211 92 250 42 276 80 254 65 245 79 235 72 216 111 197 99 183 91Z" fill="#a18b78" />
      <path d="M0 167L92 141 147 154 228 112 320 141V174H0Z" fill="#202c34" />
      <rect width="320" height="25" fill="#141b25" opacity=".85" />
      <text x="13" y="17" fontFamily="Georgia, serif" fontSize="11" fill="#f4e8d8">Kellan Photo</text>
      <text x="230" y="16" fontFamily="Arial, sans-serif" fontSize="6" fill="#e0ddd7">Gallery　 About</text>
      <g fontFamily="Georgia, serif" fill="#fff4e3">
        <text x="14" y="66" fontSize="19">Landscape</text>
        <text x="14" y="86" fontSize="19">photography</text>
      </g>
      <rect x="14" y="100" width="68" height="18" rx="2" fill="#26313a" stroke="#d5c7b6" />
      <text x="23" y="112" fontFamily="Arial, sans-serif" fontSize="7" fill="#fff4e3">View gallery</text>
    </g>}
  </svg>;
}
