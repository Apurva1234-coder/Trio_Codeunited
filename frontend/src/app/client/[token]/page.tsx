"use client";

import { FormEvent, Suspense, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { Check, Languages, Layers3, LoaderCircle } from "lucide-react";
import {
  getPublicQuestionnaire,
  submitPublicQuestionnaire,
  type PublicQuestionnaire,
  type QuestionnaireLanguage,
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
const answerKey = (token: string) => `briefready_client_answers_${token}`;
const languageKey = (token: string) => `briefready_client_language_${token}`;

export default function ClientQuestionnairePage() {
  return <Suspense fallback={<main className="public-shell"><div className="public-card">Loading questions…</div></main>}><QuestionnaireContent /></Suspense>;
}

function QuestionnaireContent() {
  const { token } = useParams<{ token: string }>();
  const [questionnaire, setQuestionnaire] = useState<PublicQuestionnaire | null>(null);
  const [language, setLanguage] = useState<QuestionnaireLanguage>("en");
  const [values, setValues] = useState<Record<string, string | string[]>>({});
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [clientName, setClientName] = useState("");
  const [loading, setLoading] = useState(true);
  const [switchingLanguage, setSwitchingLanguage] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [submitted, setSubmitted] = useState(false);
  const text = copy[language];

  useEffect(() => {
    let active = true;
    async function bootstrap() {
      const savedLanguage = window.localStorage.getItem(languageKey(token)) as QuestionnaireLanguage | null;
      const initial = languages.some((item) => item.code === savedLanguage) ? savedLanguage! : "en";
      const saved = window.localStorage.getItem(answerKey(token));
      let answerDraft: { values?: typeof values; notes?: typeof notes; clientName?: string } | null = null;
      if (saved) {
        try { answerDraft = JSON.parse(saved); }
        catch { window.localStorage.removeItem(answerKey(token)); }
      }
      await Promise.resolve();
      if (!active) return;
      if (answerDraft) {
        setValues(answerDraft.values ?? {});
        setNotes(answerDraft.notes ?? {});
        setClientName(answerDraft.clientName ?? "");
      }
      setLanguage(initial);
      try { setQuestionnaire(await getPublicQuestionnaire(token, initial)); }
      catch (reason) { if (active) setError(reason instanceof Error ? reason.message : "Unable to load questions."); }
      finally { if (active) setLoading(false); }
    }
    void bootstrap();
    return () => { active = false; };
  }, [token]);

  useEffect(() => {
    if (!loading && !submitted) window.localStorage.setItem(answerKey(token), JSON.stringify({ values, notes, clientName }));
  }, [token, values, notes, clientName, loading, submitted]);

  useEffect(() => { document.documentElement.lang = language; }, [language]);

  async function changeLanguage(next: QuestionnaireLanguage) {
    if (next === language) return;
    const previous = language;
    setLanguage(next);
    window.localStorage.setItem(languageKey(token), next);
    setSwitchingLanguage(true);
    setError("");
    try {
      const result = await getPublicQuestionnaire(token, next);
      setQuestionnaire(result);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to load this language.");
      setLanguage(previous);
      window.localStorage.setItem(languageKey(token), previous);
    } finally {
      setSwitchingLanguage(false);
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!questionnaire) return;
    setBusy(true);
    setError("");
    try {
      const answers = questionnaire.questions.map((question) => ({
        question_id: question.id,
        // Keep canonical option IDs unchanged across every display language.
        value: values[question.id] ?? null,
        display_text: question.options.length ? question.options
          .filter((option) => Array.isArray(values[question.id])
            ? (values[question.id] as string[]).includes(option.value)
            : values[question.id] === option.value)
          .map((option) => option.label).join(", ") : null,
        note: notes[question.id] ?? "",
      })).filter((answer) => answer.value !== null || answer.note.trim());
      await submitPublicQuestionnaire(token, answers, clientName, language, crypto.randomUUID());
      window.localStorage.removeItem(answerKey(token));
      setSubmitted(true);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Your answers could not be submitted.");
    } finally {
      setBusy(false);
    }
  }

  if (loading) return <main className="public-shell"><div className="public-card">{text.loading}</div></main>;
  if (error && !questionnaire) return <main className="public-shell"><div className="public-card"><Brand /><h1>{text.linkUnavailable}</h1><p>{error}</p></div></main>;
  if (submitted) return <main className="public-shell"><div className="public-card"><Brand /><div className="public-success"><Check size={24} /></div><h1>{text.submittedTitle}</h1><p>{text.submittedDescription}</p></div></main>;
  if (!questionnaire) return null;

  return <main className="public-shell"><form className="public-card" onSubmit={submit}>
    <div className="public-topline"><Brand /><label className="public-language"><Languages size={16} /><span className="sr-only">Choose language</span><select aria-label="Choose language" value={language} onChange={(event) => void changeLanguage(event.target.value as QuestionnaireLanguage)} disabled={switchingLanguage}>{languages.map((item) => <option key={item.code} value={item.code}>{item.name}</option>)}</select></label></div>
    <span className="public-kicker">{text.kicker}</span><h1>{questionnaire.project_name}</h1><p>{text.introduction}</p>
    {(questionnaire.translation_status === "unavailable" || questionnaire.translation_status === "partial") && language !== "en" && <div className="public-warning" role="status">{text.translationUnavailable}</div>}
    {switchingLanguage && <div className="public-language-loading" role="status"><LoaderCircle className="spin" size={15} />{text.translationLoading}</div>}
    <div className="public-progress">{questionnaire.questions.length} · {text.progress}</div>
    {error && <div className="public-error" role="alert">{error}</div>}
    {questionnaire.questions.map((question, index) => <fieldset className="public-question" key={question.id}>
      <legend><span>{String(index + 1).padStart(2, "0")}</span>{question.text}</legend>
      {question.help_text && <p className="public-help">{question.help_text}</p>}
      {question.options.length ? <div className="public-options">{question.options.map((option) => {
        const multi = question.question_type === "multiple_choice";
        const selected = multi ? ((values[question.id] as string[] | undefined) ?? []).includes(option.value) : values[question.id] === option.value;
        return <label className={`public-option ${selected ? "selected" : ""}`} key={option.value}>
          <input type={multi ? "checkbox" : "radio"} name={question.id} checked={selected} onChange={() => setValues((current) => {
            if (!multi) return { ...current, [question.id]: option.value };
            const old = (current[question.id] as string[] | undefined) ?? [];
            return { ...current, [question.id]: selected ? old.filter((value) => value !== option.value) : [...old, option.value] };
          })} />
          <span>{option.label}</span>
        </label>;
      })}</div> : <label className="public-input-label">{text.yourAnswer}
        <textarea value={values[question.id] as string ?? ""} onChange={(event) => setValues((current) => ({ ...current, [question.id]: event.target.value }))} rows={question.question_type === "long_text" ? 4 : 2} />
      </label>}
      {question.options.length > 0 && <label className="public-note">{text.addNote}<textarea value={notes[question.id] ?? ""} onChange={(event) => setNotes((current) => ({ ...current, [question.id]: event.target.value }))} rows={2} /></label>}
    </fieldset>)}
    <label className="public-input-label">{text.yourName}<input value={clientName} onChange={(event) => setClientName(event.target.value)} maxLength={160} /></label>
    <button className="public-submit" disabled={busy || switchingLanguage || questionnaire.questions.length === 0}>{busy ? <LoaderCircle className="spin" size={17} /> : null}{busy ? text.submitting : text.submit}</button>
    <small className="public-footnote">{text.privacy}</small>
  </form></main>;
}

function Brand() { return <div className="public-brand"><span><Layers3 size={19} /></span><strong>BriefReady</strong></div>; }
