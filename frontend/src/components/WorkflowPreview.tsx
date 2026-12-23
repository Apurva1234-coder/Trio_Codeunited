export default function WorkflowPreview() {
  return (
    <div className="workflow-preview" aria-hidden="true">
      <svg viewBox="0 0 460 258" fill="none" className="workflow-art">
        <defs>
          <radialGradient id="art-glow"><stop stopColor="#e52b18" stopOpacity=".38" /><stop offset="1" stopColor="#e52b18" stopOpacity="0" /></radialGradient>
          <linearGradient id="art-card" x2="1" y2="1"><stop stopColor="#2c1b1a" /><stop offset="1" stopColor="#171414" /></linearGradient>
          <linearGradient id="art-line"><stop stopColor="#ff6842" /><stop offset="1" stopColor="#eb122b" /></linearGradient>
          <filter id="art-shadow" x="-30%" y="-50%" width="160%" height="200%"><feDropShadow dx="0" dy="7" stdDeviation="8" floodColor="#000" floodOpacity=".45" /></filter>
        </defs>
        <ellipse cx="238" cy="130" rx="208" ry="124" fill="url(#art-glow)" />
        <g stroke="#ef402b" strokeOpacity=".18">
          <ellipse cx="238" cy="130" rx="191" ry="95" transform="rotate(-17 238 130)" />
          <ellipse cx="238" cy="130" rx="151" ry="72" transform="rotate(-17 238 130)" />
          <ellipse cx="238" cy="130" rx="110" ry="49" transform="rotate(-17 238 130)" />
        </g>
        <g stroke="url(#art-line)" strokeWidth="1.5" strokeDasharray="4 4">
          <path d="M139 76 H163 Q179 76 179 92 V119 Q179 135 195 135 H210" />
          <path d="M300 135 H321 Q337 135 337 119 V88 Q337 72 353 72 H362" />
        </g>
        <g filter="url(#art-shadow)">
          <rect x="12" y="48" width="132" height="56" rx="10" fill="url(#art-card)" stroke="#874032" />
          <rect x="190" y="108" width="133" height="57" rx="10" fill="#321b18" stroke="#ff6244" />
          <rect x="337" y="42" width="111" height="56" rx="10" fill="url(#art-card)" stroke="#874032" />
        </g>
        <g stroke="#ff7853" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
          <rect x="23" y="60" width="31" height="31" rx="7" fill="#41221c" stroke="#71402f" />
          <path d="M32 67h9l4 4v13H32z M40 67v5h5 M35 76h7 M35 80h7" />
          <rect x="201" y="121" width="31" height="31" rx="7" fill="#ef452b" stroke="#ff7853" />
          <path d="m209 137 4 4 10-11" stroke="#fff1dd" strokeWidth="2" />
          <rect x="348" y="54" width="30" height="31" rx="7" fill="#41221c" stroke="#71402f" />
          <path d="M355 63h15v15h-15z M358 67h9 M358 71h9 M358 75h6" />
        </g>
        <g fontFamily="system-ui, sans-serif">
          <g fill="#ff9879" fontSize="9" fontWeight="700" letterSpacing="1"><text x="62" y="70">INPUT</text><text x="240" y="131">VERIFIED</text><text x="385" y="64">OUTPUT</text></g>
          <g fill="#f9e9d5" fontSize="14" fontWeight="650"><text x="62" y="87">Client notes</text><text x="240" y="148">Evidence</text><text x="385" y="81">Brief</text></g>
        </g>
        <g fill="#ff6745"><circle cx="145" cy="76" r="3" /><circle cx="337" cy="94" r="3" /><circle cx="114" cy="171" r="2" /><circle cx="363" cy="162" r="2" /></g>
        <path d="M280 202v14m-7-7h14 M77 126v8m-4-4h8" stroke="#ff7952" strokeWidth="1.4" strokeLinecap="round" />
      </svg>
    </div>
  );
}
