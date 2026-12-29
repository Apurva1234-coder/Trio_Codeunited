"use client";

import { FormEvent, Fragment, Suspense, useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { useParams } from "next/navigation";
import { Check, Languages, Layers3, LoaderCircle } from "lucide-react";
import { VisualPreference } from "@/components/VisualPreference";
import { CombinedDesignPreference, designNoteParts } from "@/components/CombinedDesignPreference";
import AIPrivacyNotice from "@/components/AIPrivacyNotice";
import { ClientAccessibility, accessibilityCopy, useClientAccessibility } from "@/components/ClientAccessibility";
import accessibilityStyles from "@/components/ClientAccessibility.module.css";
import questionnaireStyles from "./questionnaire.module.css";
import {
  getAdaptiveSession, saveAdaptiveAnswer, checkAdaptiveSession, submitAdaptiveSession, uploadAdaptiveReference,
  type AdaptiveAnswer, type AdaptiveQuestion, type AdaptiveSession, type QuestionnaireLanguage,
} from "@/lib/api";
import en from "../../../../messages/en.json";
import hi from "../../../../messages/hi.json";
import mr from "../../../../messages/mr.json";
import bn from "../../../../messages/bn.json";
import ta from "../../../../messages/ta.json";
import te from "../../../../messages/te.json";

const languages: { code: QuestionnaireLanguage; name: string }[] = [
  { code: "en", name: "English" }, { code: "hi", name: "हिन्दी" },
  { code: "mr", name: "मराठी" }, { code: "bn", name: "বাংলা" },
  { code: "ta", name: "தமிழ்" }, { code: "te", name: "తెలుగు" },
];
const copy = { en, hi, mr, bn, ta, te };
const referenceCopy: Record<QuestionnaireLanguage, [string, string, string]> = {
  en: ["Reference website URL", "Upload reference image", "Reference image attached"],
  hi: ["संदर्भ वेबसाइट URL", "संदर्भ चित्र अपलोड करें", "संदर्भ चित्र जुड़ा है"],
  mr: ["संदर्भ वेबसाइट URL", "संदर्भ चित्र अपलोड करा", "संदर्भ चित्र जोडले आहे"],
  bn: ["রেফারেন্স ওয়েবসাইট URL", "রেফারেন্স ছবি আপলোড করুন", "রেফারেন্স ছবি যুক্ত হয়েছে"],
  ta: ["குறிப்பு இணையதள URL", "குறிப்புப் படத்தைப் பதிவேற்றவும்", "குறிப்புப் படம் இணைக்கப்பட்டது"],
  te: ["సూచన వెబ్‌సైట్ URL", "సూచన చిత్రాన్ని అప్‌లోడ్ చేయండి", "సూచన చిత్రం జోడించబడింది"],
};
const retryLabel: Record<QuestionnaireLanguage, string> = {
  en: "Retry check", hi: "फिर से जाँचें", mr: "पुन्हा तपासा", bn: "আবার যাচাই করুন",
  ta: "மீண்டும் சரிபார்க்கவும்", te: "మళ్లీ తనిఖీ చేయండి",
};
const followUpLabel: Record<QuestionnaireLanguage, string> = {
  en: "Adaptive follow-up question", hi: "अगला संबंधित प्रश्न",
  mr: "पुढील संबंधित प्रश्न", bn: "পরবর্তী সংশ্লিষ্ট প্রশ্ন",
  ta: "அடுத்த தொடர்புடைய கேள்வி", te: "తదుపరి సంబంధిత ప్రశ్న",
};
const updatingLabel: Record<QuestionnaireLanguage, string> = {
  en: "Updating follow-ups…", hi: "अगले प्रश्न अपडेट हो रहे हैं…",
  mr: "पुढील प्रश्न अद्ययावत होत आहेत…", bn: "পরবর্তী প্রশ্ন আপডেট হচ্ছে…",
  ta: "தொடர் கேள்விகள் புதுப்பிக்கப்படுகின்றன…", te: "తదుపరి ప్రశ్నలు నవీకరించబడుతున్నాయి…",
};
const checkCopy: Record<QuestionnaireLanguage, { checking: string; needed: string; check: string; ready: string; finish: string; correction: string }> = {
  en: { checking: "Checking if any important details are still missing…", needed: "A few additional details are needed to complete your project requirements.", check: "Check remaining details", ready: "The clarification check is complete.", finish: "Submit completed answers", correction: "Please provide a meaningful answer or select an uncertainty option." },
  hi: { checking: "ज़रूरी विवरण जाँचे जा रहे हैं…", needed: "कुछ और विवरण चाहिए।", check: "बाकी विवरण जाँचें", ready: "जाँच पूरी हुई।", finish: "उत्तर सबमिट करें", correction: "कृपया स्पष्ट उत्तर दें।" },
  mr: { checking: "महत्त्वाचे तपशील तपासत आहे…", needed: "आणखी काही तपशील आवश्यक आहेत.", check: "उर्वरित तपशील तपासा", ready: "तपासणी पूर्ण झाली.", finish: "उत्तरे पाठवा", correction: "कृपया स्पष्ट उत्तर द्या." },
  bn: { checking: "গুরুত্বপূর্ণ তথ্য যাচাই করা হচ্ছে…", needed: "আরও কিছু তথ্য প্রয়োজন।", check: "বাকি তথ্য যাচাই করুন", ready: "যাচাই সম্পূর্ণ।", finish: "উত্তর জমা দিন", correction: "অনুগ্রহ করে স্পষ্ট উত্তর দিন।" },
  ta: { checking: "முக்கிய விவரங்களைச் சரிபார்க்கிறது…", needed: "மேலும் சில விவரங்கள் தேவை.", check: "மீதமுள்ள விவரங்களைச் சரிபார்க்கவும்", ready: "சரிபார்ப்பு முடிந்தது.", finish: "பதில்களைச் சமர்ப்பிக்கவும்", correction: "தெளிவான பதிலை வழங்கவும்." },
  te: { checking: "ముఖ్యమైన వివరాలను పరిశీలిస్తోంది…", needed: "మరికొన్ని వివరాలు అవసరం.", check: "మిగిలిన వివరాలను పరిశీలించండి", ready: "పరిశీలన పూర్తయింది.", finish: "సమాధానాలను సమర్పించండి", correction: "దయచేసి స్పష్టమైన సమాధానం ఇవ్వండి." },
};
const additionalHeading: Record<QuestionnaireLanguage, string> = {
  en: "Additional clarification questions", hi: "अतिरिक्त स्पष्टीकरण प्रश्न", mr: "अतिरिक्त स्पष्टीकरण प्रश्न",
  bn: "অতিরিক্ত স্পষ্টীকরণ প্রশ্ন", ta: "கூடுதல் விளக்கக் கேள்விகள்", te: "అదనపు వివరణ ప్రశ్నలు",
};
const exclusive = new Set(["undecided", "not_sure", "help_me_decide", "no_preference"]);
const undecidedLabel: Record<QuestionnaireLanguage, string> = {
  en: "Not decided yet", hi: "अभी तय नहीं है", mr: "अजून ठरलेले नाही",
  bn: "এখনও সিদ্ধান্ত হয়নি", ta: "இன்னும் முடிவு செய்யவில்லை", te: "ఇంకా నిర్ణయించలేదు",
};
const languageKey = (token: string) => `briefready_client_language_${token}`;
const languagePreferenceEvent = "briefready:questionnaire-language";
function subscribeLanguagePreference(onChange: () => void) {
  window.addEventListener(languagePreferenceEvent, onChange);
  return () => window.removeEventListener(languagePreferenceEvent, onChange);
}
function readLanguagePreference(token: string): QuestionnaireLanguage {
  const saved = window.localStorage.getItem(languageKey(token)) as QuestionnaireLanguage | null;
  return languages.some(item => item.code === saved) ? saved! : "en";
}
const requiredLabel: Record<QuestionnaireLanguage, string> = {
  en: "Answer required", hi: "उत्तर आवश्यक है", mr: "उत्तर आवश्यक आहे",
  bn: "উত্তর প্রয়োজন", ta: "பதில் தேவை", te: "సమాధానం అవసరం",
};
const languageLabel: Record<QuestionnaireLanguage, string> = {
  en: "Choose language", hi: "भाषा चुनें", mr: "भाषा निवडा",
  bn: "ভাষা বেছে নিন", ta: "மொழியைத் தேர்ந்தெடுக்கவும்", te: "భాషను ఎంచుకోండి",
};

export default function ClientQuestionnairePage() {
  return <Suspense fallback={<main className="public-shell"><div className="public-card">Loading questions…</div></main>}><QuestionnaireContent /></Suspense>;
}

function QuestionnaireContent() {
  const { token } = useParams<{ token: string }>();
  const [session, setSession] = useState<AdaptiveSession | null>(null);
  const getLanguageSnapshot = useCallback(() => readLanguagePreference(token), [token]);
  const language = useSyncExternalStore(subscribeLanguagePreference, getLanguageSnapshot, (): QuestionnaireLanguage => "en");
  function setLanguage(next: QuestionnaireLanguage) {
    window.localStorage.setItem(languageKey(token), next);
    window.dispatchEvent(new Event(languagePreferenceEvent));
  }
  const [consentStep, setConsentStep] = useState(true);
  const [answers, setAnswers] = useState<Record<string, AdaptiveAnswer>>({});
  const [clientName, setClientName] = useState("");
  const [consent, setConsent] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [savingQuestion, setSavingQuestion] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [checking, setChecking] = useState(false);
  const [retryCheck, setRetryCheck] = useState(false);
  const [checked, setChecked] = useState(false);
  const submitting = useRef(false);
  const [switching, setSwitching] = useState(false);
  const [error, setError] = useState("");
  const [submitted, setSubmitted] = useState(false);
  const revision = useRef(0);
  const localAnswers = useRef<Record<string, AdaptiveAnswer>>({});
  const savedAnswers = useRef<Record<string, string>>({});
  const queue = useRef<Promise<void>>(Promise.resolve());
  const pending = useRef(0);
  const submissionKey = useRef("");
  const latestEdit = useRef(0);
  const latestResult = useRef<AdaptiveSession | null>(null);
  const previousIds = useRef<Set<string> | null>(null);
  const [announcement, setAnnouncement] = useState("");
  const [preferences, updatePreferences] = useClientAccessibility();
  const text = copy[language];

  async function loadSessionAfterConsent() {
    setLoading(true);
    setError("");
    try {
      const result = await getAdaptiveSession(token, language);
      setLanguage(result.language_code);
      accept(result, true);
      setConsentStep(false);
      window.localStorage.setItem(languageKey(token), result.language_code);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to load questions.");
    } finally {
      setLoading(false);
    }
  }

  function accept(result: AdaptiveSession, restore = false) {
    revision.current = result.revision;
    latestResult.current = result;
    setSession(result);
    setChecked(result.clarification_check?.status === "ready" && result.clarification_check.revision === result.revision);
    if (restore) {
      localAnswers.current = result.answers;
      savedAnswers.current = Object.fromEntries(
        Object.entries(result.answers).map(([id, answer]) => [id, JSON.stringify(answer)])
      );
      setAnswers(result.answers);
    }
  }

  useEffect(() => {
    const previous = document.documentElement.lang;
    document.documentElement.lang = language;
    return () => { document.documentElement.lang = previous; };
  }, [language]);

  useEffect(() => {
    if (!session) return;
    const ids = new Set(session.questions.map(question => question.id));
    const added = previousIds.current && [...ids].some(id => !previousIds.current?.has(id));
    previousIds.current = ids;
    if (added) {
      setAnnouncement("");
      const frame = requestAnimationFrame(() => setAnnouncement(accessibilityCopy[language][0]));
      return () => cancelAnimationFrame(frame);
    }
  }, [session, language]);

  function scrollBehavior(): ScrollBehavior {
    return preferences.reduceMotion || window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
  }

  function edit(id: string, value: AdaptiveAnswer["value"], note: string) {
    setChecked(false);
    const answer = { question_id: id, value, note, reference_id: localAnswers.current[id]?.reference_id ?? null };
    localAnswers.current = { ...localAnswers.current, [id]: answer };
    setAnswers(localAnswers.current);
    return answer;
  }

  function selectOption(question: AdaptiveQuestion, option: string) {
    const current = localAnswers.current[question.id];
    const old = Array.isArray(current?.value) ? current.value : [];
    const next = question.question_type === "multiple_choice"
      ? old.includes(option) ? old.filter(v => v !== option)
        : exclusive.has(option) ? [option] : [...old.filter(v => !exclusive.has(v)), option]
      : option;
    void save(edit(question.id, next, current?.note ?? ""));
  }

  async function addReference(question: AdaptiveQuestion, file: File) {
    setUploading(true);
    setError("");
    try {
      const { id } = await uploadAdaptiveReference(token, question.id, file);
      const current = localAnswers.current[question.id];
      const answer = { ...edit(question.id, current?.value ?? null, current?.note ?? ""), reference_id: id };
      localAnswers.current = { ...localAnswers.current, [question.id]: answer };
      setAnswers(localAnswers.current);
      await save(answer);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to upload reference image.");
    } finally { setUploading(false); }
  }

  function save(answer: AdaptiveAnswer, lang = language): Promise<void> {
    const signature = JSON.stringify(answer);
    const editNumber = ++latestEdit.current;
    pending.current += 1;
    setSaving(true);
    setSavingQuestion(answer.question_id);
    const task = queue.current.catch(() => {}).then(async () => {
      if (savedAnswers.current[answer.question_id] === signature) {
        if (editNumber === latestEdit.current && latestResult.current) accept(latestResult.current);
        return;
      }
      const result = await saveAdaptiveAnswer(token, lang, answer, revision.current, crypto.randomUUID());
      savedAnswers.current[answer.question_id] = signature;
      revision.current = result.revision;
      latestResult.current = result;
      setError("");
      if (editNumber === latestEdit.current) accept(result);
    }).finally(() => {
      pending.current -= 1;
      if (pending.current === 0) {
        setSaving(false);
        setSavingQuestion(null);
      }
    });
    queue.current = task;
    void task.catch((reason: unknown) => setError(
      reason instanceof Error ? reason.message : "Your answer could not be saved."
    ));
    return task;
  }

  async function changeLanguage(next: QuestionnaireLanguage, force = false) {
    if (next === language && !force) return;
    if (!consent) {
      setLanguage(next);
      window.localStorage.setItem(languageKey(token), next);
      return;
    }
    setSwitching(true);
    setError("");
    try {
      await queue.current;
      const result = await getAdaptiveSession(token, next);
      accept(result);
      setLanguage(next);
      window.localStorage.setItem(languageKey(token), next);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to load this language.");
    } finally { setSwitching(false); }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!session || submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError("");
    try {
      await queue.current;
      for (const question of session.questions) {
        const answer = localAnswers.current[question.id];
        if (answer) await save(answer);
      }
      if (!checked) {
        setChecking(true);
        const result = await checkAdaptiveSession(token, language, revision.current);
        setRetryCheck(false);
        accept(result);
        const first = result.questions.find(q =>
          result.correction_ids?.includes(q.id) || result.unanswered_ids.includes(q.id));
        if (first) {
          requestAnimationFrame(() => {
            const field = document.getElementById(`question-${first.id}`);
            field?.scrollIntoView({ behavior: scrollBehavior(), block: "center" });
            field?.querySelector<HTMLElement>("textarea, input, button")?.focus({ preventScroll: true });
          });
        }
        return;
      }
      if (!submissionKey.current) submissionKey.current = crypto.randomUUID();
      await submitAdaptiveSession(token, language, clientName, revision.current, submissionKey.current);
      setSubmitted(true);
    } catch (reason) {
      if (checking || !checked) setRetryCheck(true);
      setError(reason instanceof Error ? reason.message : "Your answers could not be submitted.");
    } finally { submitting.current = false; setChecking(false); setBusy(false); }
  }

  if (loading) return <main className="public-shell"><div className="public-card" role="status">{text.loading}</div></main>;
  if (consentStep && !session) return <main className={`public-shell ${accessibilityStyles.surface}`}>
    <form className={`public-card ${questionnaireStyles.form}`} onSubmit={event => event.preventDefault()}>
      <div className="public-topline"><Brand /><label className="public-language"><Languages size={16} aria-hidden="true" /><span className="sr-only">{languageLabel[language]}</span><select value={language} onChange={event => void changeLanguage(event.target.value as QuestionnaireLanguage)}><option value="en">English</option><option value="hi">हिन्दी</option><option value="mr">मराठी</option><option value="bn">বাংলা</option><option value="ta">தமிழ்</option><option value="te">తెలుగు</option></select></label></div>
      <span className="public-kicker">{text.kicker}</span><h1>{language === "en" ? "Before you begin" : languageLabel[language]}</h1>
      <AIPrivacyNotice checked={consent} language={language} onChange={value => {
        setConsent(value);
        if (value) void loadSessionAfterConsent();
      }} />
      {error && <div className="public-error" role="alert">{language === "en" ? error : accessibilityCopy[language][3]}</div>}
      {error && consent && <button type="button" className="public-option" onClick={() => void loadSessionAfterConsent()}>{language === "en" ? "Retry loading questions" : retryLabel[language]}</button>}
    </form>
  </main>;
  if (error && !session) return <main className="public-shell"><div className="public-card" role="alert"><Brand /><h1>{text.linkUnavailable}</h1><p>{language === "en" ? error : accessibilityCopy[language][3]}</p></div></main>;
  if (submitted) return <main className="public-shell"><div className="public-card" role="status"><Brand /><div className="public-success"><Check size={24} aria-hidden="true" /></div><h1>{text.submittedTitle}</h1><p>{text.submittedDescription}</p></div></main>;
  if (!session) return null;

  return <main className={`public-shell ${accessibilityStyles.surface}`} data-contrast={preferences.contrast ? "high" : "normal"}
    data-size={preferences.size} data-motion={preferences.reduceMotion ? "reduce" : "system"}>
    <form className={`public-card ${questionnaireStyles.form}`} onSubmit={submit}>
    <div className="public-topline"><Brand /><div className="public-controls">
      <ClientAccessibility language={language} preferences={preferences} onChange={updatePreferences} />
      <label className="public-language"><Languages size={16} aria-hidden="true" /><span className="sr-only">{languageLabel[language]}</span><select value={language} onChange={(event) => void changeLanguage(event.target.value as QuestionnaireLanguage)} disabled={switching || saving || busy}>{languages.map((item) => <option key={item.code} value={item.code} lang={item.code}>{item.name}</option>)}</select></label>
    </div></div>
    <span className="public-kicker">{text.kicker}</span><h1>{session.project_name}</h1><p>{text.introduction}</p>
    <AIPrivacyNotice checked={consent} language={language} onChange={value => {
      setConsent(value);
      if (value && language !== "en") {
        // The notice sets the shared consent header before this callback.
        void getAdaptiveSession(token, language).then(result => accept(result))
          .catch(reason => setError(reason instanceof Error ? reason.message : "Translation unavailable."));
      }
    }} />
    <fieldset className="privacy-gated-fields" disabled={!consent}>
    {(session.translation_status === "unavailable" || session.translation_status === "partial") && language !== "en" && <div className="public-warning" role="status">{text.translationUnavailable}</div>}
    {switching && <div className="public-language-loading" role="status"><LoaderCircle className="spin" size={15} />{text.translationLoading}</div>}
    <div className="sr-only" role="status" aria-live="polite" aria-atomic="true">{announcement}</div>
    <div className="public-progress"><span>{session.questions.length - session.unanswered_ids.length} / {session.questions.length} · {text.progress}</span>
      <progress aria-label={text.progress} value={session.questions.length - session.unanswered_ids.length} max={Math.max(1, session.questions.length)} /></div>
    {session.limit_reached && <div className="public-warning" role="status">⚠ {accessibilityCopy[language][2]}</div>}
    {session.review_ids.some((id) => !session.unanswered_ids.includes(id)) && <div className="public-warning" role="status">⚠ {accessibilityCopy[language][1]}</div>}
    {error && <div className="public-error" role="alert">{language === "en" ? error : accessibilityCopy[language][3]}</div>}
    {checking && <div className="public-warning" role="status">{checkCopy[language].checking}</div>}
    {!checking && session.clarification_check?.status === "needs_answers" && <div className="public-warning" role="status">
      {checkCopy[language].needed}
      {session.questions.filter(q => session.correction_ids?.includes(q.id) || session.unanswered_ids.includes(q.id)).map(q =>
        <button type="button" className="public-option" key={q.id}
          onClick={() => document.getElementById(`question-${q.id}`)?.scrollIntoView({ behavior: scrollBehavior(), block: "center" })}>
          {q.number} · {q.text}
        </button>)}
    </div>}
    {checked && <div className="public-warning" role="status">{checkCopy[language].ready}</div>}
    {session.questions.map((question) => <Fragment key={question.id}>
      {question.id === session.questions.find((q) => q.clarification && !q.parent_id)?.id && <h2>{additionalHeading[language]}</h2>}
      <fieldset id={`question-${question.id}`}
      className={`public-question${question.adaptive ? " adaptive-question" : ""}`}
      key={question.id} disabled={busy || switching}
      aria-describedby={question.help_text || session.unanswered_ids.includes(question.id) || session.correction_ids?.includes(question.id) ? `help-${question.id}` : undefined}
      style={question.depth ? { marginInlineStart: `${Math.min(question.depth, 4) * 14}px` } : undefined}
    >
      <legend><span>{question.number}</span>{question.text}</legend>
      {question.conflict_id && <p className="public-warning" role="status">⚠ {checkCopy[language].needed}</p>}
      {question.clarification ? <div className="adaptive-question-label">{additionalHeading[language]}</div> : question.adaptive && <div className="adaptive-question-label">{followUpLabel[language]}</div>}
      {saving && savingQuestion === question.id && <div className="adaptive-question-loading" role="status">
        <LoaderCircle className="spin" size={14} />{updatingLabel[language]}
      </div>}
      <div id={`help-${question.id}`}>
        {session.unanswered_ids.includes(question.id) && <p className="public-help">{requiredLabel[language]}</p>}
        {question.help_text && <p className="public-help">{question.help_text}</p>}
        {session.correction_ids?.includes(question.id) && <p className="public-error" role="status">{checkCopy[language].correction}</p>}
      </div>
      {question.validation_hint && session.correction_ids?.includes(question.id) &&
        <p className="public-help">{question.validation_hint}</p>}
      {question.visual_kind && (question.visual_kinds?.length ?? 0) > 1
        ? <CombinedDesignPreference question={question} language={language} answer={answers[question.id]}
            undecidedLabel={undecidedLabel[language]}
            onChange={(value, note, persist) => {
              const current = localAnswers.current[question.id];
              const next = question.question_type === "multiple_choice" && question.options.some(o => o.value === value)
                ? (() => { const old = Array.isArray(current?.value) ? current.value : [];
                    if (!persist && old.includes(value as string)) return old;
                    return old.includes(value as string) ? old.filter(v => v !== value)
                      : exclusive.has(value as string) ? [value as string] : [...old.filter(v => !exclusive.has(v)), value as string]; })()
                : value;
              const answer = edit(question.id, next, note);
              if (persist) void save(answer);
            }}
            onBlur={() => { const answer = localAnswers.current[question.id]; if (answer) void save(answer); }} />
        : question.visual_kind && <VisualPreference question={question} language={language} undecidedLabel={undecidedLabel[language]}
        value={answers[question.id]?.value} note={answers[question.id]?.note}
        onColors={(colors, custom) => {
          const current = localAnswers.current[question.id];
          const rest = (current?.note ?? "").replace(/(?:^|\n)Custom colou?rs: #[0-9a-f]{6}(?:, #[0-9a-f]{6}){2}/ig, "").trim();
          const value = question.question_type === "multiple_choice" && question.options.length
            ? [...new Set([...(Array.isArray(current?.value) ? current.value.filter(v => !exclusive.has(v)) : []), custom])]
            : custom;
          edit(question.id, value, [rest, `Custom colours: ${colors.join(", ")}`].filter(Boolean).join("\n"));
        }}
        onColorsBlur={() => { const answer = localAnswers.current[question.id]; if (answer) void save(answer); }}
        onSelect={option => {
          if (question.options.length) selectOption(question, option);
          else void save(edit(question.id, option, localAnswers.current[question.id]?.note ?? ""));
        }} />}
      {question.options.length ? !question.visual_kind && <div className="public-options">{[
        ...question.options,
        ...(!question.options.some(option => exclusive.has(option.value))
          ? [{ value: "undecided", label: undecidedLabel[language] }] : []),
      ].map((option) => {
        const value = answers[question.id]?.value;
        const multi = question.question_type === "multiple_choice";
        const selected = multi ? Array.isArray(value) && value.includes(option.value) : value === option.value;
        return <label className={`public-option ${selected ? "selected" : ""}`} key={option.value}>
          <input type={multi ? "checkbox" : "radio"} name={question.id} checked={selected}
            onChange={() => selectOption(question, option.value)} /><span>{option.label}</span>
          {selected && <Check size={16} aria-hidden />}
        </label>;
      })}</div> : question.visual_kind ? (!((question.visual_kinds?.length ?? 0) > 1) &&
        <button type="button" className="public-option" aria-pressed={answers[question.id]?.value === "undecided"}
          onClick={() => void save(edit(question.id, "undecided", localAnswers.current[question.id]?.note ?? ""))}>
          {undecidedLabel[language]}</button>) : <><label className="public-input-label">{text.yourAnswer}
        {question.question_type === "number" || question.question_type === "date" ?
        <input type={question.question_type === "number" ? "number" : "date"} step={question.question_type === "number" ? "any" : undefined}
          value={typeof answers[question.id]?.value === "string" && answers[question.id].value !== "undecided" ? answers[question.id].value as string : ""}
          onChange={(event) => { const answer = edit(question.id, event.target.value, localAnswers.current[question.id]?.note ?? ""); void save(answer); }} /> :
        <textarea value={typeof answers[question.id]?.value === "string" &&
          !["undecided", "help_me_decide", "no_preference"].includes(answers[question.id].value as string) ? answers[question.id].value as string : ""}
          maxLength={2000}
          onChange={(event) => edit(question.id, event.target.value, localAnswers.current[question.id]?.note ?? "")}
          onBlur={() => { const answer = localAnswers.current[question.id]; if (answer) void save(answer); }}
          rows={question.question_type === "long_text" ? 4 : 2} />}
      </label><button type="button" className={`public-option ${answers[question.id]?.value === "undecided" ? "selected" : ""}`}
        aria-pressed={answers[question.id]?.value === "undecided"}
        onClick={() => void save(edit(question.id, "undecided", ""))}>{undecidedLabel[language]}</button></>}
      {(question.visual_kind === "style" || question.visual_kinds?.includes("style")) && <div className="public-note">
        <label>{referenceCopy[language][0]}
          <input type="url" placeholder="https://example.com"
            value={((answers[question.id]?.note ?? "").match(/(?:^|\n)Reference website: ([^\n]*)/)?.[1]) ?? ""}
            onChange={event => {
              const current = localAnswers.current[question.id];
              const rest = (current?.note ?? "").replace(/(?:^|\n)Reference website: [^\n]*/g, "").trim();
              edit(question.id, current?.value ?? null, [rest, event.target.value ? `Reference website: ${event.target.value}` : ""].filter(Boolean).join("\n"));
            }}
            onBlur={() => { const answer = localAnswers.current[question.id]; if (answer) void save(answer); }} />
        </label>
        <label>{referenceCopy[language][1]} (PNG, JPEG, WebP · 5 MB)
          <input type="file" accept="image/png,image/jpeg,image/webp" disabled={uploading || busy}
            onChange={event => { const file = event.target.files?.[0]; if (file) void addReference(question, file); event.target.value = ""; }} />
        </label>
        {answers[question.id]?.reference_id && <small>{referenceCopy[language][2]}</small>}
      </div>}
      {(question.options.length > 0 || question.visual_kind) && <label className="public-note">{question.visual_kind
        ? ({ en: "Additional preferences (optional)", hi: "अतिरिक्त पसंद (वैकल्पिक)", mr: "अतिरिक्त पसंती (ऐच्छिक)",
          bn: "অতিরিক্ত পছন্দ (ঐচ্ছিক)", ta: "கூடுதல் விருப்பங்கள் (விருப்பத்திற்குரியது)", te: "అదనపు అభిరుచులు (ఐచ్ఛికం)" })[language]
        : text.addNote}
        <textarea value={question.visual_kind ? designNoteParts(answers[question.id]?.note ?? "").other
          .split("\n").filter(line => !/^(Reference website|Custom colou?rs): /.test(line)).join("\n") : answers[question.id]?.note ?? ""} maxLength={2000} rows={2}
          onChange={(event) => {
            const current = localAnswers.current[question.id];
            const old = current?.note ?? "";
            const retained = question.visual_kind ? old.split("\n").filter(line =>
              /^(Website style|Colour palette|Typography|Reference website|Custom colou?rs): /.test(line)) : [];
            const previousFreeText = designNoteParts(old).other.split("\n")
              .filter(line => !/^(Reference website|Custom colou?rs): /.test(line)).join("\n");
            const value = question.visual_kind && !question.options.length &&
              (current?.value == null || current.value === previousFreeText)
              ? event.target.value || null : current?.value ?? null;
            edit(question.id, value, [event.target.value, ...retained].filter(Boolean).join("\n"));
          }}
          onBlur={() => { const answer = localAnswers.current[question.id]; if (answer) void save(answer); }} />
      </label>}
    </fieldset></Fragment>)}
    <label className="public-input-label">{text.yourName}<input value={clientName} onChange={(event) => setClientName(event.target.value)} maxLength={160} /></label>
    <button className="public-submit" disabled={busy || saving || switching || uploading || !session.questions.length || session.unanswered_ids.length > 0}>
      {busy ? <LoaderCircle className="spin" size={17} /> : null}{checking ? checkCopy[language].checking : busy ? text.submitting : checked ? checkCopy[language].finish : retryCheck ? retryLabel[language] : checkCopy[language].check}
    </button>
    <small className="public-footnote">{text.privacy}</small>
    </fieldset>
  </form></main>;
}

function Brand() { return <div className="public-brand"><span><Layers3 size={19} /></span><strong>BriefReady</strong></div>; }
