"use client";

import type { AdaptiveAnswer, AdaptiveQuestion, QuestionnaireLanguage } from "@/lib/api";
import { VisualPreference } from "./VisualPreference";
import styles from "./VisualPreference.module.css";

type Kind = "style" | "palette" | "typography";
const names: Record<Kind, string> = { style: "Website style", palette: "Colour palette", typography: "Typography" };
const markers = /^(Website style|Colour palette|Typography): /;

export function designNoteParts(note: string) {
  const lines = note.split("\n");
  return { metadata: lines.filter(line => markers.test(line)), other: lines.filter(line => !markers.test(line)).join("\n") };
}

export function CombinedDesignPreference({ question, language, answer, undecidedLabel, onChange, onBlur }: {
  question: AdaptiveQuestion; language: QuestionnaireLanguage; answer?: AdaptiveAnswer;
  undecidedLabel: string; onChange: (value: AdaptiveAnswer["value"], note: string, persist: boolean) => void; onBlur: () => void;
}) {
  const kinds = question.visual_kinds ?? [];
  const hasOptions = question.options.length > 0;
  const source = hasOptions ? answer?.note ?? "" : typeof answer?.value === "string" ? answer.value : "";
  const lines = source.split("\n");
  const get = (kind: Kind) => lines.find(line => line.startsWith(names[kind] + ": "))?.slice(names[kind].length + 2) ?? "";
  function update(kind: Kind, selected: string, persist: boolean, colors?: string[]) {
    const primary = question.visual_kind;
    const selection = colors && !(hasOptions && kind === primary) ? selected + " (" + colors.join(", ") + ")" : selected;
    const values = Object.fromEntries(kinds.map(k => [k, k === kind ? selection : get(k)])) as Partial<Record<Kind, string>>;
    const structured = kinds.filter(k => values[k] && !(hasOptions && k === primary)).map(k => names[k] + ": " + values[k]);
    if (hasOptions) {
      let other = designNoteParts(answer?.note ?? "").other;
      if (colors && kind === primary) other = [other.replace(/(?:^|\n)Custom colou?rs: [^\n]*/ig, "").trim(), "Custom colours: " + colors.join(", ")].filter(Boolean).join("\n");
      onChange(kind === primary ? selected : answer?.value ?? null, [other, ...structured].filter(Boolean).join("\n"), persist);
    } else {
      const old = typeof answer?.value === "string" ? answer.value : "";
      const extra = old && !old.includes(": ") && old !== answer?.note && !["undecided", "help_me_decide", "no_preference"].includes(old)
        ? [answer?.note, old].filter(Boolean).join("\n") : answer?.note ?? "";
      onChange(structured.join("\n"), extra, persist);
    }
  }
  return <div>{kinds.map(kind => {
    const primaryOptions = hasOptions && question.visual_kind === kind;
    return <section className={styles.group} key={kind}>
      <h4>{names[kind]}</h4>
      <VisualPreference question={primaryOptions ? question : { ...question, options: [] }}
        kindOverride={kind} simple language={language} undecidedLabel={undecidedLabel}
        value={primaryOptions ? answer?.value : get(kind).split(" (#")[0]} note={
          kind === "palette" && get(kind).includes(" (#") ? "Custom colours: " + get(kind).split(" (")[1].slice(0, -1) : answer?.note
        }
        onSelect={value => update(kind, value, true)}
        onColors={(colors, custom) => update(kind, custom, false, colors)} onColorsBlur={onBlur} />
    </section>;
  })}
    <button type="button" className="public-option" onClick={() => onChange("undecided",
      designNoteParts(answer?.note ?? "").other, true)}>{undecidedLabel}</button>
  </div>;
}
