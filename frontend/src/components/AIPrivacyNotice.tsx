"use client";

import { useEffect } from "react";
import { setProcessingConsent, type QuestionnaireLanguage } from "@/lib/api";

const notices: Record<QuestionnaireLanguage, [string, string]> = {
  en: ["Submitted text, documents and media may be processed by Google Gemini and configured translation services. Avoid sharing passwords, API keys or unnecessary confidential information.", "I confirm that I have permission to share this information and understand that submitted content may be processed by external AI services."],
  hi: ["भेजे गए पाठ, दस्तावेज़ और मीडिया को Google Gemini और अनुवाद सेवाएँ संसाधित कर सकती हैं। पासवर्ड, API कुंजियाँ या अनावश्यक गोपनीय जानकारी साझा न करें।", "मैं पुष्टि करता हूँ कि मुझे यह जानकारी साझा करने की अनुमति है और समझता हूँ कि बाहरी AI सेवाएँ इसे संसाधित कर सकती हैं।"],
  mr: ["पाठ, दस्तऐवज आणि मीडिया Google Gemini व भाषांतर सेवांद्वारे प्रक्रिया केले जाऊ शकतात. पासवर्ड, API की किंवा अनावश्यक गोपनीय माहिती देऊ नका.", "मला ही माहिती सामायिक करण्याची परवानगी आहे आणि बाह्य AI सेवा तिच्यावर प्रक्रिया करू शकतात हे मला समजते."],
  bn: ["পাঠ্য, নথি ও মিডিয়া Google Gemini এবং অনুবাদ পরিষেবা প্রক্রিয়া করতে পারে। পাসওয়ার্ড, API কী বা অপ্রয়োজনীয় গোপন তথ্য দেবেন না।", "আমি নিশ্চিত করছি যে এই তথ্য শেয়ার করার অনুমতি আছে এবং বাইরের AI পরিষেবা এটি প্রক্রিয়া করতে পারে তা বুঝি।"],
  ta: ["உரை, ஆவணங்கள் மற்றும் ஊடகங்களை Google Gemini மற்றும் மொழிபெயர்ப்பு சேவைகள் செயலாக்கலாம். கடவுச்சொற்கள், API விசைகள் அல்லது தேவையற்ற ரகசியத் தகவலைப் பகிர வேண்டாம்.", "இந்தத் தகவலைப் பகிர எனக்கு அனுமதி உள்ளது என்றும் வெளிப்புற AI சேவைகள் இதைச் செயலாக்கலாம் என்றும் புரிந்துகொள்கிறேன்."],
  te: ["పాఠ్యం, పత్రాలు మరియు మీడియాను Google Gemini మరియు అనువాద సేవలు ప్రాసెస్ చేయవచ్చు. పాస్‌వర్డ్‌లు, API కీలు లేదా అనవసరమైన రహస్య సమాచారాన్ని పంచుకోవద్దు.", "ఈ సమాచారాన్ని పంచుకోవడానికి నాకు అనుమతి ఉందని, బాహ్య AI సేవలు దీనిని ప్రాసెస్ చేయవచ్చని నేను అర్థం చేసుకున్నాను."],
};

export default function AIPrivacyNotice({ checked, onChange, language = "en" }: {
  checked: boolean; onChange: (checked: boolean) => void; language?: QuestionnaireLanguage;
}) {
  useEffect(() => {
    setProcessingConsent(checked);
    return () => setProcessingConsent(false);
  }, [checked]);
  return <div className="ai-privacy-notice">
    <p>{notices[language][0]}</p>
    <label><input type="checkbox" checked={checked} onChange={event => {
      setProcessingConsent(event.target.checked);
      onChange(event.target.checked);
    }} /> <span>{notices[language][1]}</span></label>
  </div>;
}
