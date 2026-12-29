"use client";

import { useEffect, useRef, useState } from "react";
import { Accessibility, RotateCcw, X } from "lucide-react";
import type { QuestionnaireLanguage } from "@/lib/api";
import { accessibilityStorageKey, defaultAccessibilityPreferences as defaults, parsePreferences,
  type AccessibilityPreferences } from "@/lib/clientAccessibilityPreferences";
import styles from "./ClientAccessibility.module.css";

export function useClientAccessibility() {
  const [preferences, setPreferences] = useState(defaults);
  useEffect(() => {
    function load() {
      try { setPreferences(parsePreferences(localStorage.getItem(accessibilityStorageKey))); } catch { /* Storage may be disabled. */ }
    }
    const frame = requestAnimationFrame(load);
    function onStorage(event: StorageEvent) { if (event.key === accessibilityStorageKey || event.key === null) load(); }
    window.addEventListener("storage", onStorage);
    return () => { cancelAnimationFrame(frame); window.removeEventListener("storage", onStorage); };
  }, []);
  function update(next: AccessibilityPreferences) {
    setPreferences(next);
    try { localStorage.setItem(accessibilityStorageKey, JSON.stringify(next)); } catch { /* Keep settings for this visit. */ }
  }
  return [preferences, update] as const;
}

const labels: Record<QuestionnaireLanguage, string[]> = {
  en: ["Accessibility settings", "High contrast", "Text size", "Normal", "Large", "Extra large", "Reduce animations", "Reset to default", "Close"],
  hi: ["सुलभता सेटिंग्स", "अधिक कंट्रास्ट", "पाठ का आकार", "सामान्य", "बड़ा", "बहुत बड़ा", "एनिमेशन कम करें", "डिफ़ॉल्ट पर लौटें", "बंद करें"],
  mr: ["सुलभता सेटिंग्ज", "उच्च कॉन्ट्रास्ट", "मजकुराचा आकार", "सामान्य", "मोठा", "खूप मोठा", "अ‍ॅनिमेशन कमी करा", "मूळ सेटिंग्ज", "बंद करा"],
  bn: ["অ্যাক্সেসিবিলিটি সেটিংস", "উচ্চ কনট্রাস্ট", "লেখার আকার", "স্বাভাবিক", "বড়", "খুব বড়", "অ্যানিমেশন কমান", "ডিফল্টে ফিরুন", "বন্ধ করুন"],
  ta: ["அணுகல் அமைப்புகள்", "அதிக மாறுபாடு", "உரை அளவு", "இயல்பு", "பெரியது", "மிகப் பெரியது", "அசைவுகளைக் குறைக்கவும்", "இயல்புநிலைக்கு மீட்டமை", "மூடு"],
  te: ["యాక్సెసిబిలిటీ సెట్టింగ్‌లు", "అధిక కాంట్రాస్ట్", "అక్షరాల పరిమాణం", "సాధారణం", "పెద్దది", "చాలా పెద్దది", "యానిమేషన్లు తగ్గించండి", "డిఫాల్ట్‌కు మార్చండి", "మూసివేయండి"],
};

export const accessibilityCopy = {
  en: ["Additional questions are available.", "Some answers may need review after submission.", "Additional decisions may need the project owner’s review.", "Unable to complete the request. Please try again."],
  hi: ["अतिरिक्त प्रश्न उपलब्ध हैं।", "कुछ उत्तरों की समीक्षा आवश्यक हो सकती है।", "अतिरिक्त निर्णयों की समीक्षा परियोजना के मालिक को करनी पड़ सकती है।", "अनुरोध पूरा नहीं हुआ। कृपया फिर कोशिश करें।"],
  mr: ["अतिरिक्त प्रश्न उपलब्ध आहेत.", "काही उत्तरांचे पुनरावलोकन करावे लागू शकते.", "अतिरिक्त निर्णयांचे पुनरावलोकन प्रकल्प मालकाला करावे लागू शकते.", "विनंती पूर्ण झाली नाही. पुन्हा प्रयत्न करा."],
  bn: ["অতিরিক্ত প্রশ্ন রয়েছে।", "কিছু উত্তর পর্যালোচনার প্রয়োজন হতে পারে।", "অতিরিক্ত সিদ্ধান্ত প্রকল্পের মালিককে পর্যালোচনা করতে হতে পারে।", "অনুরোধ সম্পূর্ণ হয়নি। আবার চেষ্টা করুন।"],
  ta: ["கூடுதல் கேள்விகள் உள்ளன.", "சில பதில்களை மதிப்பாய்வு செய்ய வேண்டியிருக்கலாம்.", "கூடுதல் முடிவுகளைத் திட்ட உரிமையாளர் மதிப்பாய்வு செய்ய வேண்டியிருக்கலாம்.", "கோரிக்கையை முடிக்க முடியவில்லை. மீண்டும் முயலவும்."],
  te: ["అదనపు ప్రశ్నలు అందుబాటులో ఉన్నాయి.", "కొన్ని సమాధానాలకు సమీక్ష అవసరం కావచ్చు.", "అదనపు నిర్ణయాలను ప్రాజెక్ట్ యజమాని సమీక్షించాల్సి రావచ్చు.", "అభ్యర్థన పూర్తి కాలేదు. మళ్లీ ప్రయత్నించండి."],
};

export function ClientAccessibility({ language, preferences, onChange }: {
  language: QuestionnaireLanguage; preferences: AccessibilityPreferences;
  onChange: (value: AccessibilityPreferences) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const t = labels[language];
  return <>
    <button ref={trigger} type="button" className={styles.trigger} aria-label={t[0]} aria-haspopup="dialog"
      onClick={() => dialog.current?.showModal()}><Accessibility size={21} aria-hidden="true" /></button>
    <dialog ref={dialog} className={styles.dialog} aria-labelledby="client-accessibility-title"
      onClose={() => trigger.current?.focus()}>
      <div className={styles.heading}><h2 id="client-accessibility-title">{t[0]}</h2>
        <button type="button" className={styles.trigger} aria-label={t[8]} onClick={() => dialog.current?.close()}><X size={19} aria-hidden="true" /></button>
      </div>
      <label className={styles.toggle}><input type="checkbox" checked={preferences.contrast}
        onChange={e => onChange({ ...preferences, contrast: e.target.checked })} />{t[1]}</label>
      <fieldset className={styles.sizes}><legend>{t[2]}</legend>
        {(["normal", "large", "extra"] as const).map((size, i) => <label key={size}>
          <input type="radio" name="accessibility-text-size" checked={preferences.size === size}
            onChange={() => onChange({ ...preferences, size })} />{t[3 + i]}</label>)}
      </fieldset>
      <label className={styles.toggle}><input type="checkbox" checked={preferences.reduceMotion}
        onChange={e => onChange({ ...preferences, reduceMotion: e.target.checked })} />{t[6]}</label>
      <button type="button" className={styles.reset} onClick={() => onChange({ ...defaults })}>
        <RotateCcw size={16} aria-hidden="true" />{t[7]}</button>
    </dialog>
  </>;
}
