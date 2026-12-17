"use client";

import { FormEvent, Suspense, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { Check, Layers3, LoaderCircle } from "lucide-react";
import { getPublicQuestionnaire, submitPublicQuestionnaire, type PublicQuestionnaire } from "@/lib/api";

export default function ClientQuestionnairePage() {
  return <Suspense fallback={<main className="public-shell"><div className="public-card">Loading questions…</div></main>}><QuestionnaireContent /></Suspense>;
}

function QuestionnaireContent() {
  const { token } = useParams<{ token: string }>();
  const [questionnaire, setQuestionnaire] = useState<PublicQuestionnaire | null>(null);
  const [values, setValues] = useState<Record<string, string | string[]>>({});
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [clientName, setClientName] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [submitted, setSubmitted] = useState(false);

  useEffect(() => {
    getPublicQuestionnaire(token).then(setQuestionnaire).catch((reason: Error) => setError(reason.message)).finally(() => setLoading(false));
  }, [token]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!questionnaire) return;
    setBusy(true);
    setError("");
    try {
      const answers = questionnaire.questions.map((question) => ({
        question_id: question.id,
        value: values[question.id] ?? null,
        note: notes[question.id] ?? "",
      })).filter((answer) => answer.value !== null || answer.note.trim());
      await submitPublicQuestionnaire(token, answers, clientName, crypto.randomUUID());
      setSubmitted(true);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Your answers could not be submitted.");
    } finally {
      setBusy(false);
    }
  }

  if (loading) return <main className="public-shell"><div className="public-card">Loading questions…</div></main>;
  if (error && !questionnaire) return <main className="public-shell"><div className="public-card"><Brand /><h1>This link is unavailable</h1><p>{error}</p></div></main>;
  if (submitted) return <main className="public-shell"><div className="public-card"><Brand /><div className="public-success"><Check size={24} /></div><h1>Thank you, your answers are saved</h1><p>The project team can now review your answers and update the project brief.</p></div></main>;
  if (!questionnaire) return null;

  return <main className="public-shell"><form className="public-card" onSubmit={submit}>
    <Brand /><span className="public-kicker">CLIENT CLARIFICATION</span><h1>{questionnaire.project_name}</h1><p>{questionnaire.introduction}</p>
    <div className="public-progress">{questionnaire.questions.length} questions · Your answers help shape the project scope</div>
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
      })}</div> : <label className="public-input-label">Your answer
        <textarea value={values[question.id] as string ?? ""} onChange={(event) => setValues((current) => ({ ...current, [question.id]: event.target.value }))} rows={question.question_type === "long_text" ? 4 : 2} />
      </label>}
      {question.options.length > 0 && <label className="public-note">Add a detail or choose “Other” to explain<textarea value={notes[question.id] ?? ""} onChange={(event) => setNotes((current) => ({ ...current, [question.id]: event.target.value }))} rows={2} /></label>}
    </fieldset>)}
    <label className="public-input-label">Your name (optional)<input value={clientName} onChange={(event) => setClientName(event.target.value)} maxLength={160} /></label>
    <button className="public-submit" disabled={busy || questionnaire.questions.length === 0}>{busy ? <LoaderCircle className="spin" size={17} /> : null}{busy ? "Submitting answers…" : "Submit answers"}</button>
    <small className="public-footnote">Your answers will only be shared with the project team.</small>
  </form></main>;
}

function Brand() { return <div className="public-brand"><span><Layers3 size={19} /></span><strong>BriefReady</strong></div>; }
