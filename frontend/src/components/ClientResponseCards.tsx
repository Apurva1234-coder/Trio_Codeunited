"use client";

import type { QuestionnaireResponse } from "@/lib/api";
import styles from "./ClientResponseCards.module.css";

type Answer = QuestionnaireResponse["answers"][number];

function badgeFor(answer: Answer) {
  switch (answer.validation_result?.status) {
    case "valid":
    case "validated":
      return { label: "Validated", tone: "valid" };
    case "invalid":
      return { label: "Invalid answer", tone: "invalid" };
    case "conflicting":
      return { label: "Conflicting", tone: "invalid" };
    case "incomplete":
    case "ambiguous":
    case "unclear":
      return { label: "Needs clarification", tone: "clarify" };
    case "deferred":
    case "not_decided":
      return { label: "Not decided yet", tone: "pending" };
    default:
      return { label: "Awaiting validation", tone: "pending" };
  }
}

export default function ClientResponseCards({ responses, drafts, onDraft, onSave, onLoad }: {
  responses: QuestionnaireResponse[];
  drafts: Record<string, string>;
  onDraft: (id: string, text: string) => void;
  onSave: (id: string, text: string) => void;
  onLoad: () => void;
}) {
  return <section className="responses-panel">
    <div className="panel-heading">
      <div><h3>Client responses</h3><p>Review original answers and their validation status.</p></div>
      <button className="secondary-button" onClick={onLoad}>Load responses</button>
    </div>
    {responses.map(response => {
      const resolved = response.question_progress?.resolved ??
        (response.question_lifecycle ? new Set(response.question_lifecycle.filter(q => q.state === "resolved").map(q => q.id)).size : null);
      const total = response.question_progress?.shared ?? response.shared_questions?.length ?? response.answers.length;
      return <article className={styles.submission} key={response.id}>
        <header className={styles.summary}>
          <div><span className={styles.eyebrow}>Client submission</span><h4>{response.client_name || "Client"}</h4></div>
          <div className={styles.meta}>
            <span>{new Date(response.submitted_at).toLocaleString()}</span>
            <strong>{resolved === null ? "Resolution count unavailable" : `${resolved} / ${total} questions resolved`}</strong>
          </div>
        </header>
        <div className={styles.cards}>
          {response.answers.map((answer, index) => {
            const badge = badgeFor(answer);
            const multilingual = !!answer.language_code && !/^en(?:-|$)/i.test(answer.language_code);
            const sharedIndex = response.shared_questions?.findIndex(question => question.id === answer.question_id) ?? -1;
            const translation = drafts[answer.id] ?? answer.corrected_translation ?? answer.translated_text ?? "";
            return <section className={styles.card} key={answer.id}>
              <div className={styles.cardTop}>
                <span className={styles.number}>Question {(sharedIndex >= 0 ? sharedIndex : index) + 1}</span>
                <span className={`${styles.badge} ${styles[badge.tone]}`}>{badge.label}</span>
              </div>
              <h5>{answer.question_text}</h5>
              <div className={styles.answerBox}>
                <span className={styles.label}>Original Client Answer</span>
                {multilingual && <span className={styles.language}>Original language · {answer.language_code}</span>}
                <p>{answer.answer_text || String(answer.answer_value ?? "") || "No answer provided"}</p>
              </div>
              {answer.validation_result?.reason && <p className={styles.reason}>{answer.validation_result.reason}</p>}
              {multilingual && <div className={styles.translation}>
                <label className={styles.answerBox}>
                  <span className={styles.label}>English translation</span>
                  <textarea value={translation} placeholder="Translation pending" rows={3}
                    onChange={event => onDraft(answer.id, event.target.value)} />
                </label>
                <button className="secondary-button" disabled={!translation.trim()}
                  onClick={() => onSave(answer.id, translation)}>Save translation correction</button>
              </div>}
            </section>;
          })}
        </div>
        {!!response.removed_repetitive_questions?.length && <details className={styles.history}>
          <summary>Repetitive questions removed ({response.removed_repetitive_questions.length})</summary>
          {response.removed_repetitive_questions.map(item => <p key={item.id}>
            Removed · {item.text}<br />Kept · {item.kept_text}<br />{item.reason}
          </p>)}
        </details>}
        {!!response.repeated_question_answers?.length && <details className={styles.history}>
          <summary>Repeated question answers ({response.repeated_question_answers.length})</summary>
          {response.repeated_question_answers.map(item => <p key={item.answer_id}>
            {response.answers.find(answer => answer.id === item.answer_id)?.question_text} · {item.reason}
          </p>)}
        </details>}
      </article>;
    })}
    {!responses.length && <p className="empty-inline">No responses loaded yet.</p>}
  </section>;
}
