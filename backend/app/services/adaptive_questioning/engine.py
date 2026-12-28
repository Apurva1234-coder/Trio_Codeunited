"""Project-scoped session projections. No writes or provider calls."""

import json
import re
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from uuid import NAMESPACE_URL, uuid5

from app.engines import build_questions, requirement_identity
from app.registries import CAPABILITY_REGISTRY, QUESTION_TEMPLATE_REGISTRY
from app.schemas import AnalysisCandidate
from app.services.discovery import (
    _decision_titles_are_close_aliases, _evaluate, _requirements_supporting, complexity_exploration,
)

RULES = json.loads(Path(__file__).with_name("rules.json").read_text(encoding="utf-8"))
LIVE_RULES = json.loads(Path(__file__).with_name("live_rules.json").read_text(encoding="utf-8"))
DECISION_RULES = [*RULES["decisions"], *LIVE_RULES]
UNKNOWN = {"undecided", "not_sure", "help_me_decide", "other", "no_preference"}
EXCLUSIVE = {"undecided", "not_sure", "help_me_decide", "no_preference"}
PARENT_ALIASES = {
    "accepted payment method": ("payment method", "online payment method", "payment option"),
    "sign in method": ("login method", "sign in option"),
    "notification channel": ("notification method",),
    "delivery coverage": ("delivery area",),
}
MAX_QUESTIONS = 128


def _clarification_question(slot, row, rid, rule, blocker_counts=None):
    """Use the normal deterministic question builder against one temporary decision.

    Rules supply templates only for adaptive decisions absent from the shared registry.
    No ORM rows, drafts, providers or project revisions are changed here.
    """
    identity = requirement_identity(slot["identity_key"])
    templates = [t.model_dump(mode="json") for t in QUESTION_TEMPLATE_REGISTRY.templates]
    if rule and not any(requirement_identity(t["requirement_identity"]) == identity for t in templates):
        templates.append({
            "requirement_identity": identity, "text": rule["text"],
            "why_it_matters": "This decision affects the selected capability.",
            "priority": slot["importance"], "internal_intent": identity,
            "question_type": "multiple_choice" if rule.get("multiple") else "single_choice",
            "options": rule.get("options", []), "help_text": "",
        })
    projected = {
        "id": rid, "identity_key": identity, "title": row.title if row else slot["title"],
        "description": row.description if row else slot["description"],
        "status": "unclear" if row and row.status == "unclear" else "missing",
        "applicability": row.applicability if row else "applicable",
        "disposition": "included", "kind": slot["kind"],
        "decision_owner": slot["decision_owner"], "importance": slot["importance"],
        "activation_reason": (row.activation_reason or "") if row else "",
        "uncertainty_reason": getattr(row, "uncertainty_reason", "") if row else "",
    }
    questions = build_questions(AnalysisCandidate(), [projected], question_templates=templates,
                                blocker_counts=blocker_counts)
    return questions[0] if questions else None


def derived_id(project_id: str, identity: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"briefready:{project_id}:derived:{identity}"))


def draft_question_id(project_id: str, requirement_id: str) -> str:
    key = sha256(f"adaptive:{requirement_id}".encode()).hexdigest()
    return str(uuid5(NAMESPACE_URL, f"briefready:{project_id}:question:{key}"))


def normalize_answer(question: dict, answer: dict) -> object | None:
    """Only canonical option values can drive a branch."""
    options = {option["value"] for option in question.get("options", [])}
    value = answer.get("value")
    if value == "undecided" or value == ["undecided"]:
        return None
    if options:
        values = value if isinstance(value, list) else [value]
        if not values or any(not isinstance(v, str) or v not in options for v in values):
            return None
        aliases = question.get("canonical_option_values", {})
        known = [aliases.get(v, v) for v in values if v not in UNKNOWN]
        if not known or (len(values) > 1 and EXCLUSIVE.intersection(values)):
            return None
        return list(dict.fromkeys(known)) if isinstance(value, list) else known[0]
    if isinstance(value, str) and question.get("canonical_text_values"):
        aliases = question["canonical_text_values"]
        parts = [part.strip().casefold() for part in value.split(",") if part.strip()]
        if parts and all(part in aliases for part in parts):
            values = list(dict.fromkeys(aliases[part] for part in parts))
            return values[0] if len(values) == 1 else values
    return None


def _verified_quotes(row, sources):
    return [str(e.get("quote", "")) for e in row.evidence or []
            if e.get("verified") and e.get("quote")
            and e["quote"] in sources.get(e.get("source_id"), "")]


def _source_value(row, sources):
    # A narrow literal recognizer for existing payment evidence without canonical values.
    # Negated, uncertain and contradictory statements are deliberately not inferred.
    if row.status != "confirmed" or row.disposition != "included":
        return None
    quotes = _verified_quotes(row, sources)
    sentences = [s for quote in quotes for s in re.split(r"(?<=[.!?])\s+|\n+", quote)]
    text = " ".join(s for s in sentences if not re.search(
        r"\b(no|not|never|without|maybe|might|unsure|except)\b", s, re.I))
    if not text:
        return None
    identity = requirement_identity(row.identity_key or row.title)
    if identity == "payment method":
        values = []
        if re.search(r"\bonline\b", text, re.I):
            values.append("online")
        if re.search(r"\bcash on delivery\b|\bpay on delivery\b", text, re.I):
            values.append("delivery")
        if re.search(r"\bpay (?:at|on) (?:pickup|collection|the store)\b", text, re.I):
            values.append("collection")
        return values[0] if len(values) == 1 else values or None
    if identity == "accepted payment method":
        values = [key for key, pattern in (
            ("upi", r"\bupi\b"), ("debit_card", r"\bdebit cards?\b"),
            ("credit_card", r"\bcredit cards?\b"), ("wallets", r"\bdigital wallets?\b"),
            ("net_banking", r"\bnet banking\b"),
        ) if re.search(pattern, text, re.I)]
        return values or None
    if identity == "payment gateway provider":
        values = [key for key in ("razorpay", "cashfree", "payu") if re.search(rf"\b{key}\b", text, re.I)]
        return values[0] if len(values) == 1 else None
    return None


def _known_payment_detail(identity, rows, sources):
    """Recognize explicit payment details in confirmed, verified source evidence."""
    patterns = {
        "accepted payment method": r"\b(upi|credit cards?|debit cards?|net banking|digital wallets?)\b",
        "payment gateway provider": r"\b(razorpay|cashfree|payu)\b",
        "upi payment handling": r"\b(qr.code|payment intent|gateway integration)\b",
        "offline payment arrangement": r"\b(cash on delivery|cash at (?:the )?store|cash at pickup)\b",
    }
    pattern = patterns.get(identity)
    if not pattern:
        return False
    for row in rows:
        if row.status != "confirmed" or row.disposition != "included" or row.review_state != "clear":
            continue
        for quote in _verified_quotes(row, sources):
            for sentence in re.split(r"(?<=[.!?])\s+|\n+", quote):
                if re.search(r"\b(no|not|never|without|maybe|might|unsure|except)\b", sentence, re.I):
                    continue
                if (re.search(r"\b(pay|paying|payment|payments|upi|gateway|checkout)\b", sentence, re.I)
                        and re.search(pattern, sentence, re.I)):
                    return True
    return False


def _projection(row, value=None):
    return SimpleNamespace(
        id=row.id, title=row.title, description=row.description, category=row.category,
        evidence=[*(row.evidence or []), *([{"quote": row.title, "session_only": True}]
                   if value is not None else [])], status="confirmed" if value is not None else row.status,
        disposition="included" if value is not None else row.disposition,
        applicability="applicable" if value is not None else row.applicability,
        review_state="clear" if value is not None else row.review_state,
        canonical_value=value if value is not None else row.canonical_value,
    )


def _matching_parents(rule, overlay, affected, active_caps, baseline_caps):
    """Return reachable parent identities whose canonical choices activate this rule."""
    if rule.get("on_capability"):
        cap = rule["on_capability"]
        if cap not in active_caps:
            return None
        definition = next(c for c in CAPABILITY_REGISTRY.capabilities if c.key == cap)
        parents = _capability_parents(definition, overlay, affected)
        return parents if parents or cap not in baseline_caps else None
    conditions = rule.get("conditions") or [rule]
    matched = []
    for condition in conditions:
        identity = requirement_identity(condition["parent"])
        for parent in (identity, *PARENT_ALIASES.get(identity, ())):
            row = overlay.get(parent)
            if (parent not in affected or not row or row.status != "confirmed"
                    or row.disposition != "included" or row.applicability != "applicable"
                    or row.review_state != "clear"):
                continue
            value = row.canonical_value
            values = value if isinstance(value, list) else [value]
            if any(v in condition["values"] for v in values):
                matched.append(parent)
    return matched or None


def _known_rule_detail(rule, rows, sources):
    pattern = rule.get("known_pattern")
    if not pattern:
        return False, None
    for row in rows:
        if row.status != "confirmed" or row.disposition != "included" or row.review_state != "clear":
            continue
        for quote in _verified_quotes(row, sources):
            for sentence in re.split(r"(?<=[.!?])\s+|\n+", quote):
                if not re.search(r"\b(no|not|never|without|maybe|might|unsure|except)\b", sentence, re.I) and re.search(
                    pattern, sentence, re.I
                ):
                    values = [key for key, term in rule.get("evidence_values", {}).items()
                              if re.search(r"\b" + re.escape(term) + r"\b", sentence, re.I)]
                    value = (values if rule.get("multiple") else values[0]) if values else None
                    return True, value
    return False, None


def _capability_parents(cap, overlay, affected):
    direct = [requirement_identity(c.decision_identity) for c in cap.activation_conditions]
    if direct:
        return [key for key in direct if key in affected]
    supported, _ = _requirements_supporting(cap, overlay)
    ids = {row.id for row in supported}
    return sorted(key for key in affected if key in overlay and overlay[key].id in ids)


def _question_tree(questions, initial, active):
    """Place descendants directly after their parent, with stable display numbering."""
    roots = [q["id"] for q in initial if q["id"] in active]
    original = set(roots)
    children = {}
    for qid, q in questions.items():
        if qid not in active or qid in original:
            continue
        parent = q.get("parent_id")
        if parent in active and parent != qid:
            children.setdefault(parent, []).append(qid)
        else:
            roots.append(qid)
    ordered, seen = [], set()

    def visit(qid, path, parent=None):
        if qid in seen:
            return
        seen.add(qid)
        q = questions[qid]
        ids = q.get("related_requirement_ids", [])
        ordered.append({**q, "parent_id": parent, "depth": len(path) - 1,
                        "number": ".".join([f"{path[0]:02d}", *map(str, path[1:])]),
                        "order": len(ordered), "decision_id": ids[0] if len(ids) == 1 else None,
                        "target_requirement_ids": ids, "applicability": "applicable"})
        for index, child in enumerate(children.get(qid, []), 1):
            visit(child, [*path, index], qid)

    for index, root in enumerate(roots, 1):
        visit(root, [index])
    for qid in questions:
        if qid in active and qid not in seen:
            visit(qid, [len(ordered) + 1])
    return ordered


def _slot_projection(project_id, slot, capability, parents=()):
    identity = requirement_identity(slot.identity)
    return {
        "id": derived_id(project_id, identity), "identity_key": identity,
        "title": slot.title, "description": slot.description, "category": slot.category,
        "importance": slot.importance, "decision_owner": slot.decision_owner,
        "capability": capability, "kind": slot.kind,
        "parents": [requirement_identity(p) for p in parents],
    }


def _plan(caps, overlay, assessments):
    # Existing negative assessments remain authoritative. Newly activated
    # registry branches can be evaluated from their explicit conditions.
    plan = complexity_exploration(caps, overlay)
    excluded = {key for key, state in (assessments or {}).items()
                if state in {"not_applicable", "developer_owned"}}
    plan["entries"] = [entry for entry in plan["entries"]
                       if not excluded.intersection(entry["path"])]
    return plan


def _applicable_in_session(identity, row, overlay, active_caps):
    rule = next((r for r in DECISION_RULES if requirement_identity(r["identity"]) == identity), None)
    if rule:
        if rule.get("on_capability"):
            return rule["on_capability"] in active_caps
        conditions = rule.get("conditions") or [rule]
        observed, matched = False, False
        for condition in conditions:
            key = requirement_identity(condition["parent"])
            for parent in (key, *PARENT_ALIASES.get(key, ())):
                decision = overlay.get(parent)
                if not decision or decision.status != "confirmed" or decision.canonical_value is None:
                    continue
                observed = True
                value = decision.canonical_value
                matched |= any(v in condition["values"] for v in (value if isinstance(value, list) else [value]))
        if observed and not matched:
            return False
    if row and row.origin == "rule_derived" and row.active_parent_capability_keys:
        return bool(set(row.active_parent_capability_keys) & active_caps)
    return True


def project_session(project_id, rows, initial, answers, sources, assessments=None, pre_submission=False,
                    blocker_counts=None, decision_overrides=None):
    """Evaluate only supported branches against an in-memory answer overlay."""
    suppressed = set()
    from app.services.answer_validation import DEFERRED_REASON
    suppressed.update(row.id for row in rows if row.uncertainty_reason == DEFERRED_REASON)
    # The shared snapshot can contain multiple wordings for one decision. Prefer
    # an answered instance so resuming an older session does not discard input.
    if pre_submission:
        # Reuse the existing conservative alias matcher only for decisions with
        # identical, nonempty dependency targets and ownership.
        initial_targets = {rid for q in initial for rid in q.get("related_requirement_ids", [])}
        answered_targets = {q["related_requirement_ids"][0]: answers[q["id"]].get("value")
                            for q in initial if len(q.get("related_requirement_ids", [])) == 1
                            and q["id"] in answers}
        groups = {}
        for row in rows:
            parents = tuple(sorted(row.parent_requirement_ids or []))
            if parents and row.kind == "decision" and row.status in {"missing", "unclear"}:
                groups.setdefault((parents, row.decision_owner), []).append(row)
        for group in groups.values():
            group.sort(key=lambda row: (row.id not in answered_targets, row.id not in initial_targets, row.id))
            kept = []
            for row in group:
                if any(_decision_titles_are_close_aliases(row, other) and
                       (row.id not in answered_targets or other.id not in answered_targets
                        or answered_targets[row.id] == answered_targets[other.id]) for other in kept):
                    suppressed.add(row.id)
                else:
                    kept.append(row)
        row_keys = {r.id: requirement_identity(r.identity_key or r.title) for r in rows}
        chosen = {}
        for q in initial:
            ids = q.get("related_requirement_ids", [])
            if len(ids) == 1 and ids[0] in suppressed:
                continue
            key = row_keys.get(ids[0]) if len(ids) == 1 else None
            key = key or f"question:{q['id']}"
            if key not in chosen or (q["id"] in answers and chosen[key]["id"] not in answers):
                chosen[key] = q
        initial = list(chosen.values())
    by_identity = {requirement_identity(row.identity_key or row.title): row for row in rows}
    templates = {requirement_identity(t.requirement_identity): t
                 for t in QUESTION_TEMPLATE_REGISTRY.templates}
    questions = {q["id"]: dict(q) for q in initial}
    rows_by_id = {row.id: row for row in rows}
    for q in questions.values():
        ids = q.get("related_requirement_ids", [])
        row = rows_by_id.get(ids[0]) if len(ids) == 1 else None
        if not row:
            continue
        identity = requirement_identity(row.identity_key or row.title)
        if q.get("options"):
            if identity in {"accepted payment method", "payment method", "online payment method", "payment option"}:
                labels = {
                    "digital wallets": "wallets", "digital wallet": "wallets", "wallets": "wallets",
                    "credit or debit cards": "cards", "credit debit cards": "cards", "cards": "cards",
                    "credit cards": "credit_card", "credit card": "credit_card",
                    "debit cards": "debit_card", "debit card": "debit_card", "upi": "upi",
                    "bank transfer": "bank_transfer", "bank transfers": "bank_transfer",
                    "net banking": "net_banking", "online payment": "online", "online payments": "online",
                }
                labels = {requirement_identity(label): value for label, value in labels.items()}
                q["canonical_option_values"] = {
                    o["value"]: labels[requirement_identity(o.get("label", ""))]
                    for o in q["options"] if requirement_identity(o.get("label", "")) in labels
                }
            continue
        rule = next((r for r in DECISION_RULES if requirement_identity(r["identity"]) == identity), None)
        template = templates.get(identity)
        if identity in {"accepted payment method", "payment method", "online payment method", "payment option"}:
            options = RULES["payment_options"]
        else:
            options = rule.get("options", []) if rule else (
                [option.model_dump() for option in template.options] if template else [])
        if options:
            q["canonical_text_values"] = {
                str(alias).casefold(): option["value"] for option in options
                if option["value"] not in UNKNOWN for alias in (option["value"], option["label"])
            }
    active = set(questions)
    targets = {}
    for q in initial:
        ids = q.get("related_requirement_ids", [])
        if len(ids) == 1:
            targets[ids[0]] = q["id"]
    overlay = {key: _projection(row, _source_value(row, sources)) if row.canonical_value is None
               and row.review_state == "clear" else _projection(row)
               for key, row in by_identity.items()}
    # Seed a registry condition from an explicit confirmed payment statement.
    # This is a session projection only and never writes a canonical requirement.
    payment_key = requirement_identity("accepted payment methods")
    if _known_payment_detail(payment_key, rows, sources) and (
        payment_key not in overlay or overlay[payment_key].status == "missing"
    ):
        evidence = [e for row in rows if row.status == "confirmed" and row.review_state == "clear"
                    for e in row.evidence or [] if e.get("verified")]
        probe = SimpleNamespace(
            id=derived_id(project_id, payment_key), title="Accepted payment methods",
            description="", category="payments", evidence=evidence, status="confirmed",
            disposition="included", applicability="applicable", review_state="clear", canonical_value=None,
            identity_key="accepted payment methods",
        )
        probe.canonical_value = _source_value(probe, sources)
        if probe.canonical_value:
            overlay[payment_key] = (
                _projection(by_identity[payment_key], probe.canonical_value)
                if payment_key in by_identity else probe
            )
    baseline_caps = {cap.key for cap in CAPABILITY_REGISTRY.capabilities
                     if _evaluate(cap, overlay) is True}
    baseline_nodes = {entry["node"].key for entry in _plan(
        baseline_caps, overlay, assessments
    )["entries"] if entry["state"] is True}
    affected = set()
    for qid, answer in answers.items():
        q = questions.get(qid)
        if not q:
            continue
        ids = q.get("related_requirement_ids", [])
        value = normalize_answer(q, answer)
        for key, row in by_identity.items():
            if row.id in ids and value is not None and row.status != "confirmed":
                branch_value = ["online", "delivery"] if key == "payment method" and value == "both" else value
                overlay[key] = _projection(row, branch_value)
                affected.add(key)
    for key, row in by_identity.items():
        if row.id in (decision_overrides or {}):
            overlay[key] = _projection(row, decision_overrides[row.id])
            affected.add(key)

    generated = {}
    blocked = False
    deferred = set()
    visited = set()
    for _ in range(8):
        changed = False
        if pre_submission:
            identities_by_id = {r.id: key for key, r in by_identity.items()}
            for key, row in by_identity.items():
                if (row.id in suppressed or row.status not in {"missing", "unclear"} or row.applicability not in {"applicable", "conditional"}
                        or row.disposition == "excluded" or row.decision_owner not in {"client", "joint"}
                        or row.kind != "decision"):
                    continue
                generated.setdefault(key, {
                    "id": row.id, "identity_key": key, "title": row.title,
                    "description": row.description, "category": row.category,
                    "importance": row.importance, "decision_owner": row.decision_owner,
                    "capability": next(iter(row.active_parent_capability_keys or []), None),
                    "kind": row.kind,
                    "parents": [identities_by_id[p] for p in row.parent_requirement_ids or []
                                if p in identities_by_id],
                })
        relevant = affected | ({key for key, row in overlay.items()
                                if row.status == "confirmed" and row.disposition == "included"
                                and row.review_state == "clear"} if pre_submission else set())
        for cap in CAPABILITY_REGISTRY.capabilities:
            if _evaluate(cap, overlay) is not True:
                continue
            cap_parents = _capability_parents(cap, overlay, affected)
            if cap.key in baseline_caps and not cap_parents and not pre_submission:
                continue
            for slot in cap.generated_requirement_slots:
                if slot.kind != "decision" or slot.decision_owner not in {"client", "joint"}:
                    continue
                identity = requirement_identity(slot.identity)
                if _known_payment_detail(identity, rows, sources):
                    continue
                generated.setdefault(identity, _slot_projection(
                    project_id, slot, cap.key, cap_parents
                ))
        active_caps = {cap.key for cap in CAPABILITY_REGISTRY.capabilities
                       if _evaluate(cap, overlay) is True}
        plan = _plan(active_caps, overlay, assessments)
        blocked = blocked or plan["truncated"]
        for entry in plan["entries"]:
            node_parents = {requirement_identity(c.decision_identity) for c in entry["node"].conditions}
            if entry["state"] is True and (pre_submission or entry["node"].key not in baseline_nodes or node_parents & affected):
                node = entry["node"]
                if node.decision.kind != "decision" or node.decision.decision_owner not in {"client", "joint"}:
                    continue
                identity = requirement_identity(node.decision.identity)
                generated.setdefault(identity, _slot_projection(
                    project_id, node.decision, node.capability_key,
                    [c.decision_identity for c in node.conditions],
                ))
        for rule in DECISION_RULES:
            parents = _matching_parents(rule, overlay, relevant, active_caps, baseline_caps)
            if parents is None:
                continue
            if rule.get("on_capability"):
                cap = next(c for c in CAPABILITY_REGISTRY.capabilities if c.key == rule["on_capability"])
                parents = _capability_parents(cap, overlay, affected)
            identity = requirement_identity(rule["identity"])
            known, known_value = _known_rule_detail(rule, rows, sources)
            if known:
                existing = by_identity.get(identity)
                if (known_value is not None and identity not in affected
                        and (not existing or existing.status != "confirmed" or existing.canonical_value is None)
                        and (not existing or existing.disposition != "excluded" and existing.review_state == "clear")):
                    if existing:
                        overlay[identity] = _projection(existing, known_value)
                    else:
                        overlay[identity] = SimpleNamespace(
                            id=derived_id(project_id, identity), title=rule["identity"].title(),
                            description=rule["text"], category=rule.get("category", "general"),
                            evidence=[], status="confirmed", disposition="included",
                            applicability="applicable", review_state="clear", canonical_value=known_value,
                        )
                    affected.add(identity)
                    changed = True
                continue
            if _known_payment_detail(identity, rows, sources):
                continue
            slot = generated.setdefault(identity, {
                "id": derived_id(project_id, identity), "identity_key": identity,
                "title": rule["identity"].title(), "description": rule["text"],
                "category": rule.get("category", "payments"), "importance": "high", "decision_owner": "client",
                "capability": rule.get("capability"), "kind": "decision",
                "parents": parents,
            })
            slot["parents"] = list(dict.fromkeys([*slot.get("parents", []), *parents]))
        for identity, slot in list(generated.items()):
            if identity in visited:
                continue
            row = by_identity.get(identity)
            if row and row.id in suppressed:
                continue
            if pre_submission and not _applicable_in_session(identity, row, overlay, active_caps):
                continue
            visited.add(identity)
            if len(visited) > 256:
                blocked = True
                break
            if identity not in affected:
                affected.add(identity)
                changed = True
            if row and (row.disposition == "excluded" or (row.review_state == "required" and row.disposition != "conflicting")
                        or row.status == "confirmed" or row.decision_owner not in {"client", "joint"}):
                continue
            if row and row.origin != "rule_derived" and not row.parent_capability_keys and row.applicability not in {"applicable", "conditional"}:
                continue
            rid = row.id if row else slot["id"]
            if rid in targets:
                qid = targets[rid]
                active.add(qid)
            else:
                qid = draft_question_id(project_id, rid)
                rule = next((r for r in DECISION_RULES if requirement_identity(r["identity"]) == identity), None)
                built = _clarification_question(slot, row, rid, rule, blocker_counts)
                if not built:
                    # The shared builder deliberately omits decisions without a safe
                    # client-facing question. Keep the decision for review.
                    blocked = True
                    deferred.add(identity)
                    continue
                text = built["text"]
                options = built.get("options", [])
                if identity == "accepted payment method":
                    options = RULES["payment_options"]
                parent_id = None
                for parent_identity in slot.get("parents", []):
                    parent_row = by_identity.get(parent_identity)
                    parent_slot = generated.get(parent_identity)
                    parent_overlay = overlay.get(parent_identity)
                    candidate_id = (parent_row.id if parent_row else parent_slot["id"] if parent_slot
                                    else parent_overlay.id if parent_overlay else None)
                    if candidate_id in targets:
                        parent_id = candidate_id
                        break
                questions[qid] = {
                    "id": qid, "text": text, "options": options,
                    "question_type": "multiple_choice" if identity == "accepted payment method"
                    else built["question_type"],
                    "help_text": built.get("help_text", ""), "related_requirement_ids": [rid], "adaptive": True,
                    "parent_id": targets.get(parent_id) if parent_id else
                    targets.get(next(iter(row.parent_requirement_ids or []), "")) if row else None,
                }
                targets[rid] = qid
                active.add(qid)
            answer = answers.get(qid)
            value = normalize_answer(questions[qid], answer) if answer else None
            if value is not None and identity not in overlay:
                overlay[identity] = SimpleNamespace(
                    id=rid, title=slot["title"], description=slot["description"],
                    category=slot["category"], evidence=[{"quote": slot["title"], "session_only": True}], status="confirmed",
                    disposition="included", applicability="applicable", review_state="clear",
                    canonical_value=value,
                )
                affected.add(identity)
                changed = True
            elif value is not None and row and row.status != "confirmed" and overlay[identity].canonical_value != value:
                overlay[identity] = _projection(row, value)
                affected.add(identity)
                changed = True
        if not changed:
            break
    else:
        blocked = True
    # A changed prerequisite can deactivate a question that was in the original
    # snapshot. Recompute without its answer so descendants cannot remain active.
    final_caps = {cap.key for cap in CAPABILITY_REGISTRY.capabilities
                  if _evaluate(cap, overlay) is True}
    final_nodes = {entry["node"].key for entry in _plan(
        final_caps, overlay, assessments
    )["entries"] if entry["state"] is True}
    deactivated_nodes = baseline_nodes - final_nodes
    deactivated_identities = {
        requirement_identity(node.decision.identity)
        for node in CAPABILITY_REGISTRY.complexity_nodes if node.key in deactivated_nodes
    }
    rows_by_id = {row.id: row for row in rows}
    hidden = set()
    for question in initial:
        ids = question.get("related_requirement_ids", [])
        if ids and all(rid in suppressed for rid in ids):
            hidden.add(question["id"])
            continue
        row = rows_by_id.get(ids[0]) if len(ids) == 1 else None
        if row:
            identity = requirement_identity(row.identity_key or row.title)
            rule = next((r for r in DECISION_RULES if requirement_identity(r["identity"]) == identity), None)
            if rule and not rule.get("on_capability"):
                conditions = rule.get("conditions") or [rule]
                parent_questions, matches = [], False
                for condition in conditions:
                    key = requirement_identity(condition["parent"])
                    for parent in (key, *PARENT_ALIASES.get(key, ())):
                        projected = overlay.get(parent)
                        if not projected or projected.id not in targets:
                            continue
                        parent_questions.append(targets[projected.id])
                        value = projected.canonical_value
                        values = value if isinstance(value, list) else [value]
                        matches = matches or (projected.status == "confirmed" and
                                              any(v in condition["values"] for v in values))
                if (parent_questions and not matches and
                        (any(qid in answers for qid in parent_questions) or question["id"] in answers)):
                    hidden.add(question["id"])
        if not row or row.origin != "rule_derived":
            continue
        parents = set(row.active_parent_capability_keys or [])
        if ((parents & baseline_caps and not parents & final_caps)
                or requirement_identity(row.identity_key or row.title) in deactivated_identities):
            hidden.add(question["id"])
    if hidden:
        return project_session(project_id, rows,
            [q for q in initial if q["id"] not in hidden],
            {key: value for key, value in answers.items() if key not in hidden}, sources, assessments,
            pre_submission, blocker_counts, decision_overrides)
    # Initial questions remain in their original order. Only reachable generated branches
    # are included in this projection; historical answers are kept in the session.
    visible = _question_tree(questions, initial, active)
    if len(visible) > max(MAX_QUESTIONS, len(initial)):
        blocked = True
        deferred.update(q["id"] for q in visible[max(MAX_QUESTIONS, len(initial)):])
        visible = visible[:max(MAX_QUESTIONS, len(initial))]
    visible_ids = {q["id"] for q in visible}
    unresolved = [q["id"] for q in visible if not answers.get(q["id"]) or
                  answers[q["id"]].get("value") in (None, "", []) or
                  isinstance(answers[q["id"]].get("value"), str) and not answers[q["id"]]["value"].strip()]
    review = [q["id"] for q in visible if q["id"] in answers
              and normalize_answer(q, answers[q["id"]]) is None]
    corrections = []
    from app.services.answer_validation import date_valid, text_issue
    for q in visible:
        value = (answers.get(q["id"]) or {}).get("value")
        if value == "undecided" or value == ["undecided"]:
            continue
        if not q.get("options") and q.get("question_type") in {"short_text", "long_text"}:
            if text_issue(value, q["text"]) == "invalid":
                corrections.append(q["id"])
                continue
        if q.get("question_type") == "date" and value not in (None, "") and not date_valid(value):
            corrections.append(q["id"])
            continue
        if q.get("question_type") == "number" and value not in (None, ""):
            try:
                valid = Decimal(str(value)).is_finite()
            except InvalidOperation:
                valid = False
            if not valid:
                corrections.append(q["id"])
                continue
        if q["id"] not in review or not q.get("canonical_text_values"):
            continue
        # Flag obvious incomplete entries in closed decision domains. Longer
        # free-text explanations remain available for final interpretation.
        if isinstance(value, str) and re.fullmatch(r"([a-zA-Z])\1{2,}", value.strip()):
            corrections.append(q["id"])
    return {
        "questions": visible, "active_ids": sorted(visible_ids),
        "unanswered_ids": unresolved, "review_ids": review, "correction_ids": corrections,
        "limit_reached": blocked, "deferred_decisions": sorted(deferred),
        "complete": not unresolved and not blocked and not review,
        "derived": {slot["id"]: slot for slot in generated.values() if slot["id"] not in
                    {row.id for row in rows} and targets.get(slot["id"]) in visible_ids},
    }
