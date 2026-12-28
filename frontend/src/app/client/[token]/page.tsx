"use client";

import { FormEvent, Fragment, Suspense, useEffect, useRef, useState } from "react";
import { useParams } from "next/navigation";
import { Check, Languages, Layers3, LoaderCircle } from "lucide-react";
import {
  getAdaptiveSession, saveAdaptiveAnswer, checkAdaptiveSession, submitAdaptiveSession,
  type AdaptiveAnswer, type AdaptiveSession, type QuestionnaireLanguage,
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

export default function ClientQuestionnairePage() {
  return <Suspense fallback={<main className="public-shell"><div className="public-card">Loading questions…</div></main>}><QuestionnaireContent /></Suspense>;
}

function QuestionnaireContent() {
  const { token } = useParams<{ token: string }>();
  const [session, setSession] = useState<AdaptiveSession | null>(null);
  const [language, setLanguage] = useState<QuestionnaireLanguage>("en");
  const [answers, setAnswers] = useState<Record<string, AdaptiveAnswer>>({});
  const [clientName, setClientName] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [savingQuestion, setSavingQuestion] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [checking, setChecking] = useState(false);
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
  const text = copy[language];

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
    let active = true;
    const saved = window.localStorage.getItem(languageKey(token)) as QuestionnaireLanguage | null;
    const initial = languages.some((item) => item.code === saved) ? saved! : "en";
    void getAdaptiveSession(token, initial).then((result) => {
      if (active) { setLanguage(initial); accept(result, true); }
    }).catch((reason: unknown) => {
      if (active) setError(reason instanceof Error ? reason.message : "Unable to load questions.");
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [token]);

  useEffect(() => { document.documentElement.lang = language; }, [language]);

  function edit(id: string, value: AdaptiveAnswer["value"], note: string) {
    setChecked(false);
    const answer = { question_id: id, value, note };
    localAnswers.current = { ...localAnswers.current, [id]: answer };
    setAnswers(localAnswers.current);
    return answer;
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

  async function changeLanguage(next: QuestionnaireLanguage) {
    if (next === language) return;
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
        accept(result);
        return;
      }
      if (!submissionKey.current) submissionKey.current = crypto.randomUUID();
      await submitAdaptiveSession(token, language, clientName, revision.current, submissionKey.current);
      setSubmitted(true);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Your answers could not be submitted.");
    } finally { submitting.current = false; setChecking(false); setBusy(false); }
  }

  if (loading) return <main className="public-shell"><div className="public-card">{text.loading}</div></main>;
  if (error && !session) return <main className="public-shell"><div className="public-card"><Brand /><h1>{text.linkUnavailable}</h1><p>{error}</p></div></main>;
  if (submitted) return <main className="public-shell"><div className="public-card"><Brand /><div className="public-success"><Check size={24} /></div><h1>{text.submittedTitle}</h1><p>{text.submittedDescription}</p></div></main>;
  if (!session) return null;

  return <main className="public-shell"><form className="public-card" onSubmit={submit}>
    <div className="public-topline"><Brand /><label className="public-language"><Languages size={16} /><span className="sr-only">Choose language</span><select aria-label="Choose language" value={language} onChange={(event) => void changeLanguage(event.target.value as QuestionnaireLanguage)} disabled={switching || saving || busy}>{languages.map((item) => <option key={item.code} value={item.code}>{item.name}</option>)}</select></label></div>
    <span className="public-kicker">{text.kicker}</span><h1>{session.project_name}</h1><p>{text.introduction}</p>
    {(session.translation_status === "unavailable" || session.translation_status === "partial") && language !== "en" && <div className="public-warning" role="status">{text.translationUnavailable}</div>}
    {switching && <div className="public-language-loading" role="status"><LoaderCircle className="spin" size={15} />{text.translationLoading}</div>}
    <div className="public-progress">{session.questions.length - session.unanswered_ids.length} / {session.questions.length} · {text.progress}</div>
    {session.limit_reached && <div className="public-warning" role="status">Additional decisions may need the project owner’s review.</div>}
    {session.review_ids.some((id) => !session.unanswered_ids.includes(id)) && <div className="public-warning" role="status">Some answers may need review after submission.</div>}
    {error && <div className="public-error" role="alert">{error}</div>}
    {checking && <div className="public-warning" role="status">{checkCopy[language].checking}</div>}
    {!checking && session.clarification_check?.status === "needs_answers" && <div className="public-warning" role="status">{checkCopy[language].needed}</div>}
    {checked && <div className="public-warning" role="status">{checkCopy[language].ready}</div>}
    {session.questions.map((question) => <Fragment key={question.id}>
      {question.id === session.questions.find((q) => q.clarification && !q.parent_id)?.id && <h2>{additionalHeading[language]}</h2>}
      <fieldset
      className={`public-question${question.adaptive ? " adaptive-question" : ""}`}
      key={question.id} disabled={busy || switching}
      style={question.depth ? { marginInlineStart: `${Math.min(question.depth, 4) * 14}px` } : undefined}
    >
      <legend><span>{question.number}</span>{question.text}</legend>
      {question.conflict_id && <p className="public-warning" role="status">⚠ {checkCopy[language].needed}</p>}
      {question.clarification ? <div className="adaptive-question-label">{additionalHeading[language]}</div> : question.adaptive && <div className="adaptive-question-label">{followUpLabel[language]}</div>}
      {saving && savingQuestion === question.id && <div className="adaptive-question-loading" role="status">
        <LoaderCircle className="spin" size={14} />{updatingLabel[language]}
      </div>}
      {question.help_text && <p className="public-help">{question.help_text}</p>}
      {session.correction_ids?.includes(question.id) && <p className="public-error">{checkCopy[language].correction}</p>}
      {question.options.length ? <div className="public-options">{[
        ...question.options,
        ...(!question.options.some(option => exclusive.has(option.value))
          ? [{ value: "undecided", label: undecidedLabel[language] }] : []),
      ].map((option) => {
        const value = answers[question.id]?.value;
        const multi = question.question_type === "multiple_choice";
        const selected = multi ? Array.isArray(value) && value.includes(option.value) : value === option.value;
        return <label className={`public-option ${selected ? "selected" : ""}`} key={option.value}>
          <input type={multi ? "checkbox" : "radio"} name={question.id} checked={selected} onChange={() => {
            const current = localAnswers.current[question.id];
            const old = Array.isArray(current?.value) ? current.value : [];
            const next = multi
              ? old.includes(option.value) ? old.filter((v) => v !== option.value)
                : exclusive.has(option.value) ? [option.value]
                : [...old.filter((v) => !exclusive.has(v)), option.value]
              : option.value;
            void save(edit(question.id, next, current?.note ?? ""));
          }} /><span>{option.label}</span>
        </label>;
      })}</div> : <><label className="public-input-label">{text.yourAnswer}
        {question.question_type === "number" || question.question_type === "date" ?
        <input type={question.question_type === "number" ? "number" : "date"} step={question.question_type === "number" ? "any" : undefined}
          value={typeof answers[question.id]?.value === "string" && answers[question.id].value !== "undecided" ? answers[question.id].value as string : ""}
          onChange={(event) => { const answer = edit(question.id, event.target.value, ""); void save(answer); }} /> :
        <textarea value={typeof answers[question.id]?.value === "string" && answers[question.id].value !== "undecided" ? answers[question.id].value as string : ""} maxLength={2000}
          onChange={(event) => edit(question.id, event.target.value, localAnswers.current[question.id]?.note ?? "")}
          onBlur={() => { const answer = localAnswers.current[question.id]; if (answer) void save(answer); }}
          rows={question.question_type === "long_text" ? 4 : 2} />}
      </label><button type="button" className={`public-option ${answers[question.id]?.value === "undecided" ? "selected" : ""}`}
        aria-pressed={answers[question.id]?.value === "undecided"}
        onClick={() => void save(edit(question.id, "undecided", ""))}>{undecidedLabel[language]}</button></>}
      {question.options.length > 0 && <label className="public-note">{text.addNote}
        <textarea value={answers[question.id]?.note ?? ""} maxLength={2000} rows={2}
          onChange={(event) => edit(question.id, localAnswers.current[question.id]?.value ?? null, event.target.value)}
          onBlur={() => { const answer = localAnswers.current[question.id]; if (answer) void save(answer); }} />
      </label>}
    </fieldset></Fragment>)}
    <label className="public-input-label">{text.yourName}<input value={clientName} onChange={(event) => setClientName(event.target.value)} maxLength={160} /></label>
    <button className="public-submit" disabled={busy || saving || switching || !session.questions.length || session.unanswered_ids.length > 0}>
      {busy ? <LoaderCircle className="spin" size={17} /> : null}{checking ? checkCopy[language].checking : busy ? text.submitting : checked ? checkCopy[language].finish : session.clarification_check?.round ? checkCopy[language].check : text.submit}
    </button>
    <small className="public-footnote">{text.privacy}</small>
  </form></main>;
}

function Brand() { return <div className="public-brand"><span><Layers3 size={19} /></span><strong>BriefReady</strong></div>; }
