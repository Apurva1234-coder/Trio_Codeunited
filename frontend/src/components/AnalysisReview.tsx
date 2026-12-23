"use client";

import { useState } from "react";
import { AlertTriangle, ChevronDown, ClipboardList } from "lucide-react";
import styles from "./AnalysisReview.module.css";

type Finding = { title: string; reason: string };
type Category = "duplicates" | "capabilities" | "incomplete" | "other";
type Classified = Finding & { index: number; category: Category; warning: boolean };

const categories: { key: Category; label: string; badge: string }[] = [
  { key: "duplicates", label: "Duplicate Proposals", badge: "Duplicate proposals" },
  { key: "capabilities", label: "Capabilities Requiring Review", badge: "Capabilities to review" },
  { key: "incomplete", label: "Incomplete Analysis", badge: "Incomplete analysis" },
  { key: "other", label: "Other Findings", badge: "Other findings" },
];

function classify(finding: Finding, index: number): Classified {
  const text = `${finding.title} ${finding.reason}`;
  // Review items currently contain only a title and a reason. Use explicit wording
  // and leave ambiguous findings in Other Findings.
  const duplicate = /\b(?:duplicates? (?:a|an|the|another|existing|registered)|duplicate (?:proposal|component|requirement))\b/i.test(text);
  const incomplete = /\b(?:discovery incomplete|analysis incomplete|investigation incomplete|incomplete (?:discovery|analysis|investigation)|(?:discovery|investigation|analysis) (?:failed|was skipped)|safety limit|discovery limit)\b/i.test(text);
  const capability = /\bcapabilit(?:y|ies)\b/i.test(text);
  const category: Category = incomplete ? "incomplete" : duplicate ? "duplicates" : capability ? "capabilities" : "other";
  const warning = incomplete || /\b(?:critical|conflicting|conflicts with|failed|could not complete)\b/i.test(text);
  return { ...finding, index, category, warning };
}

export default function AnalysisReview({ findings }: { findings: Finding[] }) {
  const [expanded, setExpanded] = useState(false);
  if (!findings.length) return null;
  const items = findings.map(classify);
  const warnings = items.filter(item => item.warning);
  const duplicateGroups = new Map<string, Classified[]>();
  for (const item of items.filter(item => item.category === "duplicates")) {
    const group = duplicateGroups.get(item.reason) ?? [];
    group.push(item);
    duplicateGroups.set(item.reason, group);
  }

  return (
    <section className={styles.panel} aria-label="Analysis Review">
      <h3 className={styles.panelHeading}><button type="button" className={styles.toggle} aria-expanded={expanded}
        aria-controls="analysis-review-content" onClick={() => setExpanded(value => !value)}>
        <span className={styles.heading}>
          <span className={styles.icon}><ClipboardList size={19} aria-hidden="true" /></span>
          <span>Analysis Review</span>
          <span className={styles.total}>{items.length} {items.length === 1 ? "finding" : "findings"}</span>
          <ChevronDown className={styles.chevron} size={18} aria-hidden="true" />
        </span>
        <span className={styles.badges}>
          {categories.map(category => {
            const count = items.filter(item => item.category === category.key).length;
            return count > 0 && <span key={category.key} className={`${styles.badge} ${styles[category.key]}`}>{count} {category.badge}</span>;
          })}
        </span>
      </button></h3>
      {!expanded && warnings.length > 0 && <div className={styles.warningSummary}>
        <AlertTriangle size={16} aria-hidden="true" />
        <div>{warnings.map(item => <p key={item.index}><strong>{item.title}</strong> — {item.reason}</p>)}</div>
      </div>}
      <div id="analysis-review-content" className={`${styles.expand} ${expanded ? styles.open : ""}`}
        aria-hidden={!expanded} inert={!expanded}>
        <div className={styles.clip}>
          <div className={styles.sections}>
            {categories.map(category => {
              const entries = items.filter(item => item.category === category.key);
              if (!entries.length) return null;
              return <section key={category.key} className={`${styles.group} ${styles[category.key]}`}>
                <h4>{category.label} <span>{entries.length}</span></h4>
                {category.key === "duplicates" ? Array.from(duplicateGroups.entries()).map(([reason, group]) => (
                  <div key={reason} className={styles.entry}>
                    <p>{reason}</p>
                    <ul className={styles.chips}>{group.map(item => <li key={item.index}>{item.title}</li>)}</ul>
                  </div>
                )) : entries.map(item => <div key={item.index} className={styles.entry}>
                  <div className={styles.entryTitle}><strong>{item.title}</strong>
                    {category.key === "capabilities" && <span className={styles.status}>Review needed</span>}
                    {item.warning && <AlertTriangle size={15} aria-label="Warning" />}
                  </div>
                  <p>{item.reason}</p>
                </div>)}
              </section>;
            })}
          </div>
        </div>
      </div>
    </section>
  );
}
