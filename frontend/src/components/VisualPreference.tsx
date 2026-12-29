"use client";

import { Check } from "lucide-react";
import type { AdaptiveQuestion, QuestionnaireLanguage } from "@/lib/api";
import { WebsitePreview } from "./WebsitePreview";
import styles from "./VisualPreference.module.css";

const labels = {
  en: ["Modern and minimal", "Professional and corporate", "Elegant and premium", "Creative and colourful", "Dark and modern", "Custom style", "Ocean", "Warm earth", "Forest", "Monochrome", "Custom colours", "Modern sans serif", "Elegant serif", "Rounded and friendly", "Bold display", "Let the designer decide", "No preference"],
  hi: ["आधुनिक और सरल", "पेशेवर और कॉर्पोरेट", "सुरुचिपूर्ण और प्रीमियम", "रचनात्मक और रंगीन", "डार्क और आधुनिक", "अपनी शैली", "समुद्री", "गर्म मिट्टी", "जंगल", "एकरंगी", "अपने रंग", "आधुनिक सैंस सेरिफ़", "सुरुचिपूर्ण सेरिफ़", "गोल और मैत्रीपूर्ण", "बोल्ड डिस्प्ले", "डिज़ाइनर तय करे", "कोई पसंद नहीं"],
  mr: ["आधुनिक आणि साधी", "व्यावसायिक", "अभिजात आणि प्रीमियम", "सर्जनशील आणि रंगीत", "गडद आणि आधुनिक", "स्वतःची शैली", "समुद्र", "उबदार माती", "जंगल", "एकरंगी", "स्वतःचे रंग", "आधुनिक सॅन्स सेरिफ", "अभिजात सेरिफ", "गोलाकार आणि मैत्रीपूर्ण", "बोल्ड डिस्प्ले", "डिझायनर ठरवेल", "विशेष पसंती नाही"],
  bn: ["আধুনিক ও সরল", "পেশাদার", "মার্জিত ও প্রিমিয়াম", "সৃজনশীল ও রঙিন", "ডার্ক ও আধুনিক", "নিজস্ব শৈলী", "সমুদ্র", "উষ্ণ মাটি", "বন", "একরঙা", "নিজস্ব রং", "আধুনিক স্যান্স", "মার্জিত সেরিফ", "গোলাকার ও বন্ধুত্বপূর্ণ", "বোল্ড ডিসপ্লে", "ডিজাইনার ঠিক করবেন", "কোনো পছন্দ নেই"],
  ta: ["நவீன எளிமை", "தொழில்முறை", "நேர்த்தியான உயர்தரம்", "படைப்பாற்றல் மற்றும் வண்ணம்", "இருள் நவீனம்", "தனிப்பயன் பாணி", "கடல்", "வெப்பமான மண்", "காடு", "ஒற்றை நிறம்", "தனிப்பயன் நிறங்கள்", "நவீன சான்ஸ்", "நேர்த்தியான செரிஃப்", "வட்டமான நட்பு", "தடித்த எழுத்து", "வடிவமைப்பாளர் தீர்மானிக்கட்டும்", "விருப்பம் இல்லை"],
  te: ["ఆధునిక సరళత", "వృత్తిపరమైనది", "సొగసైన ప్రీమియం", "సృజనాత్మక రంగులు", "డార్క్ ఆధునికం", "సొంత శైలి", "సముద్రం", "వెచ్చని నేల", "అడవి", "ఒకే రంగు", "సొంత రంగులు", "ఆధునిక సాన్స్", "సొగసైన సెరిఫ్", "గుండ్రని స్నేహపూర్వక", "బోల్డ్ డిస్ప్లే", "డిజైనర్ నిర్ణయించాలి", "ప్రాధాన్యం లేదు"],
} satisfies Record<QuestionnaireLanguage, string[]>;
const palettes = [
  ["#173b65", "#38a3d1", "#e8f5fa", "#102538"],
  ["#78462d", "#c68150", "#f2dfc5", "#42291e"],
  ["#245b45", "#72a77a", "#e0efce", "#183a32"],
  ["#232323", "#686868", "#c9c9c9", "#f6f6f6"],
];
const fonts = [
  { heading: "Arial, sans-serif", body: "Arial, sans-serif", weight: 600 },
  { heading: "Georgia, serif", body: "Georgia, serif", weight: 400 },
  { heading: "'Trebuchet MS', sans-serif", body: "'Trebuchet MS', sans-serif", weight: 600 },
  { heading: "Impact, 'Arial Black', sans-serif", body: "Arial, sans-serif", weight: 400 },
];

export function VisualPreference({ question, language, value, onSelect, undecidedLabel, note, onColors, onColorsBlur, kindOverride, simple = false }: {
  question: AdaptiveQuestion; language: QuestionnaireLanguage;
  value: unknown;
  onSelect: (value: string) => void;
  undecidedLabel: string;
  note?: string;
  onColors?: (colors: string[], customValue: string) => void;
  onColorsBlur?: () => void;
  kindOverride?: "style" | "palette" | "typography";
  simple?: boolean;
}) {
  const kind = kindOverride ?? question.visual_kind;
  if (!kind) return null;
  const indices = kind === "style" ? [0, 1, 2, 3, 4, 5] : kind === "palette" ? [6, 7, 8, 9, 10] : [11, 12, 13, 14];
  const options = question.options.length
    ? [...question.options.map(option => ({ label: option.label, value: option.value, index: option.visual_index ?? -1, swatches: option.visual_swatches ?? [] })),
      ...(!question.options.some(option => ["undecided", "not_sure", "help_me_decide", "no_preference"].includes(option.value))
        ? [{ label: undecidedLabel, value: "undecided", index: -1, swatches: [] as string[] }] : [])]
    : indices.concat(simple ? [] : [15, 16]).map(index => ({ label: labels[language][index],
        value: index === 15 ? "help_me_decide" : index === 16 ? "no_preference" : labels[language][index], index, swatches: [] as string[] }));
  const customOption = question.options.find(option => option.visual_index === 10 || option.value === "other");
  const customValue = customOption?.value ?? (!question.options.length ? labels[language][10] : "");
  const customSelected = customValue && (value === customValue || Array.isArray(value) && value.includes(customValue));
  const savedColors = note?.match(/Custom colou?rs: (#[0-9a-f]{6}(?:, #[0-9a-f]{6}){2})/i)?.[1].split(", ");
  const colors = savedColors ?? ["#2563eb", "#ffffff", "#111827"];
  return <><div className={`${styles.grid} ${styles[kind]}`}>
    {options.map(option => {
      const selected = Array.isArray(value) ? value.includes(option.value) :
        value === option.value || (!question.options.length && typeof value === "string" &&
          option.index >= 0 && Object.values(labels).some(items => items[option.index] === value));
      const palette = palettes[(option.index >= 6 && option.index <= 9 ? option.index - 6 : Math.max(0, option.index)) % palettes.length];
      return <button type="button" key={option.value} aria-pressed={selected}
        className={`${styles.tile} ${selected ? styles.selected : ""}`} onClick={() => onSelect(option.value)}>
        {selected && <span className={styles.check} aria-hidden><Check size={15} strokeWidth={3} /></span>}
        {kind === "style" && option.index >= 0 && option.index < 5 &&
          <WebsitePreview variant={option.index} />}
        {kind === "palette" && (option.swatches.length > 0 || option.index >= 6 && option.index <= 9) &&
          <span className={styles.swatches} aria-hidden>{(option.swatches.length ? option.swatches : palette).map(color => <i key={color} style={{ background: color }} />)}</span>}
        {kind === "typography" && option.index >= 11 && option.index <= 14 &&
          <span className={styles.fontPreview} aria-hidden>
            <strong style={{ fontFamily: fonts[option.index - 11].heading, fontWeight: fonts[option.index - 11].weight }}>Aa</strong>
            <span><b style={{ fontFamily: fonts[option.index - 11].heading, fontWeight: fonts[option.index - 11].weight }}>Heading</b>
              <small style={{ fontFamily: fonts[option.index - 11].body }}>Body text sample</small></span>
          </span>}
        <span className={styles.caption}>{option.label}</span>
      </button>;
    })}
  </div>
  {kind === "palette" && customValue && onColors && <fieldset className={styles.custom}>
    <legend>{labels[language][10]}</legend>
    <div>{colors.map((color, index) => <label key={index}>
      <span>{color}</span><input type="color" value={color} aria-label={`${labels[language][10]} ${index + 1}`}
        onChange={event => onColors(colors.map((old, i) => i === index ? event.target.value : old), customValue)}
        onBlur={onColorsBlur} />
    </label>)}</div>
  </fieldset>}
  </>;
}
