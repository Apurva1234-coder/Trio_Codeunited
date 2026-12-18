from types import SimpleNamespace

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database import Base
from app.engines import build_questions
from app.models import Project, Requirement
from app.registries.schemas import ActivationCondition
from app.registries.service import QUESTION_TEMPLATE_REGISTRY
from app.schemas import AnalysisCandidate
from app.services.architecture import project_graph, resolve_project_architecture
from app.services.discovery import (
    _condition_value,
    expand_capability_requirements,
)
from app.services.readiness import project_readiness


def _database():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return engine


def _decision(db: Session, project: Project, value: str | None, status="confirmed") -> Requirement:
    row = Requirement(
        project_id=project.id,
        identity_key="payment method",
        title="Payment method",
        description="How customers pay.",
        category="payments",
        status=status,
        importance="high",
        decision_owner="client",
        evidence=[],
        canonical_value=value,
        origin="client",
        disposition="included",
        review_state="clear",
    )
    db.add(row)
    db.flush()
    return row


def _children(db: Session, project: Project) -> list[Requirement]:
    return [
        row for row in db.scalars(
            select(Requirement).where(Requirement.project_id == project.id)
        ).all()
        if "online_payments" in (row.parent_capability_keys or [])
    ]


def test_capability_activation_creates_stable_questions_and_deactivates_without_deletion():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Payment workflow test")
        db.add(project)
        db.flush()
        payment = _decision(db, project, "online")

        activated = expand_capability_requirements(db, project.id)
        children = _children(db, project)

        assert "online_payments" in activated.active_capabilities
        assert {row.identity_key for row in children} == {
            "accepted payment method",
            "payment failure handling",
            "refund handling",
        }
        assert all(row.applicability == "applicable" for row in children)
        assert all(row.origin == "rule_derived" for row in children)

        stable_ids = {row.identity_key: row.id for row in children}
        again = expand_capability_requirements(db, project.id)
        assert again.changed_ids == ()

        payment.canonical_value = "collection"
        expand_capability_requirements(db, project.id)
        db.flush()
        deactivated = _children(db, project)
        assert {row.identity_key: row.id for row in deactivated} == stable_ids
        assert all(row.applicability == "not_applicable" for row in deactivated)
    engine.dispose()


def test_unknown_activation_stays_conditional_and_does_not_claim_readiness():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Undecided payment test")
        db.add(project)
        db.flush()
        _decision(db, project, None, status="missing")

        result = expand_capability_requirements(db, project.id)
        children = _children(db, project)

        assert "online_payments" not in result.active_capabilities
        assert len(children) == 3
        assert all(row.applicability == "conditional" for row in children)
    engine.dispose()


def test_accounts_capability_separates_account_need_from_sign_in_method():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Account method decision test")
        db.add(project)
        db.flush()
        db.add(Requirement(
            project_id=project.id,
            identity_key="user account",
            title="User accounts",
            description="People need an account.",
            category="accounts",
            status="confirmed",
            kind="decision",
            canonical_value="accounts_required",
            importance="medium",
            decision_owner="client",
            evidence=[{"quote": "Users need an account."}],
            origin="client",
            disposition="included",
            review_state="clear",
        ))
        db.flush()

        expansion = expand_capability_requirements(db, project.id)
        sign_in = db.scalar(select(Requirement).where(
            Requirement.project_id == project.id,
            Requirement.identity_key == "sign in method",
        ))

        assert "accounts" in expansion.active_capabilities
        assert sign_in is not None
        assert sign_in.kind == "decision"
        assert sign_in.status == "missing"
        assert sign_in.applicability == "applicable"

        questions = build_questions(
            AnalysisCandidate(),
            [{
                "id": sign_in.id,
                "identity_key": sign_in.identity_key,
                "title": sign_in.title,
                "status": sign_in.status,
                "applicability": sign_in.applicability,
                "disposition": sign_in.disposition,
                "importance": sign_in.importance,
            }],
            question_templates=[item.model_dump(mode="json") for item in QUESTION_TEMPLATE_REGISTRY.templates],
        )
        assert questions[0]["text"] == "How should people sign in to their account?"
    engine.dispose()


def test_paid_storage_expands_to_billing_and_storage_decisions_and_components():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Paid team storage")
        db.add(project)
        db.flush()
        requirement = Requirement(
            project_id=project.id,
            identity_key="pay monthly for additional storage",
            title="Pay monthly for additional storage",
            description="Teams pay monthly to add storage.",
            category="commercial",
            status="confirmed",
            kind="requirement",
            importance="high",
            decision_owner="client",
            evidence=[{"source_id": "source-1", "quote": "pay monthly for additional storage", "verified": True}],
            origin="ai",
            disposition="included",
            review_state="clear",
        )
        db.add(requirement)
        db.flush()

        expansion = expand_capability_requirements(db, project.id)
        decisions = {
            row.identity_key: row
            for row in db.scalars(select(Requirement).where(
                Requirement.project_id == project.id,
            )).all()
        }
        resolve_project_architecture(db, project, domain_keys=["general"])
        graph = project_graph(db, project.id)
        component_labels = {
            node["label"] for node in graph["nodes"] if node["type"] == "component"
        }

        assert {"recurring_billing", "storage_entitlements"}.issubset(
            set(expansion.active_capabilities)
        )
        assert decisions["billing collection method"].kind == "decision"
        assert decisions["billing collection method"].status == "missing"
        assert decisions["storage limit behavior"].kind == "decision"
        assert decisions["storage limit behavior"].status == "missing"
        assert "Recurring billing management" in component_labels
        assert "Storage allowance management" in component_labels
        blocking_decisions = {
            graph_node["label"]
            for blocker in graph["blockers"]
            if (graph_node := next(
                node for node in graph["nodes"] if node["id"] == blocker["requirement_id"]
            ))
        }
        assert {"Billing collection method", "Storage limit behavior"}.issubset(blocking_decisions)
    engine.dispose()


def test_activation_operators_use_three_valued_results():
    row = Requirement(
        project_id="p",
        identity_key="payment method",
        title="Payment method",
        description="",
        category="payments",
        status="confirmed",
        importance="medium",
        decision_owner="client",
        evidence=[],
        canonical_value=["online", "collection"],
        origin="client",
        disposition="included",
        review_state="clear",
    )
    decisions = {"payment method": row}

    assert _condition_value(
        ActivationCondition(
            decision_identity="payment method", operator="contains", value="online"
        ),
        decisions,
    ) is True
    assert _condition_value(
        ActivationCondition(
            decision_identity="payment method", operator="all_of", value=["online", "collection"]
        ),
        decisions,
    ) is True
    assert _condition_value(
        ActivationCondition(decision_identity="unknown decision", operator="known"),
        decisions,
    ) is False


def test_inapplicable_or_conditional_parent_does_not_reuse_stale_canonical_value():
    decision = Requirement(
        project_id="p", identity_key="payment method", title="Payment method", description="",
        category="payments", status="confirmed", applicability="conditional", importance="high",
        decision_owner="client", evidence=[], canonical_value="online", origin="client",
        disposition="included", review_state="clear",
    )
    condition = ActivationCondition(
        decision_identity="payment method", operator="equals", value="online"
    )
    decisions = {"payment method": decision}
    assert _condition_value(condition, decisions) is None
    decision.applicability = "not_applicable"
    assert _condition_value(condition, decisions) is False


def test_explicitly_excluded_requirement_never_supports_a_lexical_capability(monkeypatch):
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Excluded capability")
        db.add(project)
        db.flush()
        row = Requirement(
            project_id=project.id, identity_key="online payment", title="Online payment",
            description="", category="payments", status="confirmed", applicability="conditional",
            importance="medium", decision_owner="client",
            evidence=[{"quote": "online payments"}], origin="client",
            disposition="excluded", review_state="clear",
        )
        db.add(row)
        db.flush()
        monkeypatch.setattr(
            "app.services.discovery.CAPABILITY_REGISTRY",
            SimpleNamespace(capabilities=[SimpleNamespace(
                key="online_payment", label="Online payment", aliases=["online payment"],
                activation_mode="all", activation_conditions=[],
                generated_requirement_slots=[SimpleNamespace(
                    identity="provider choice", title="Provider choice", description="",
                    category="payments", importance="medium", decision_owner="client",
                )],
            )]),
        )
        result = expand_capability_requirements(db, project.id)
        assert "online_payment" not in result.active_capabilities
        assert db.scalar(select(Requirement).where(
            Requirement.project_id == project.id,
            Requirement.identity_key == "provider choice",
        )) is None
    engine.dispose()


def test_shared_derived_slot_uses_all_current_supporters_independent_of_registry_order(monkeypatch):
    def module(key, decision_identity):
        return SimpleNamespace(
            key=key,
            label=key.replace("_", " "),
            aliases=[],
            activation_mode="all",
            activation_conditions=[ActivationCondition(
                decision_identity=decision_identity, operator="equals", value="yes"
            )],
            generated_requirement_slots=[SimpleNamespace(
                identity="shared delivery preference", title="Delivery preference",
                description="How the item is delivered.", category="delivery",
                importance="medium", decision_owner="client",
            )],
        )

    first = module("courier_delivery", "courier option")
    second = module("store_collection", "collection option")
    engine = _database()
    results = []
    for order in ((first, second), (second, first)):
        monkeypatch.setattr(
            "app.services.discovery.CAPABILITY_REGISTRY",
            SimpleNamespace(capabilities=list(order)),
        )
        with Session(engine) as db:
            project = Project(name="Composed delivery test")
            db.add(project)
            db.flush()
            for identity, value in (("courier option", "yes"), ("collection option", "no")):
                db.add(Requirement(
                    project_id=project.id, identity_key=identity, title=identity.title(),
                    description="", category="delivery", status="confirmed", importance="medium",
                    decision_owner="client", evidence=[], canonical_value=value, origin="client",
                    disposition="included", review_state="clear",
                ))
            db.flush()
            expand_capability_requirements(db, project.id)
            slot = db.scalar(select(Requirement).where(
                Requirement.project_id == project.id,
                Requirement.identity_key == "shared delivery preference",
            ))
            results.append((slot.applicability, slot.active_parent_capability_keys, slot.parent_capability_keys))
            parent_by_identity = {
                row.identity_key: row
                for row in db.scalars(select(Requirement).where(Requirement.project_id == project.id)).all()
            }
            parent_by_identity["collection option"].canonical_value = "yes"
            expand_capability_requirements(db, project.id)
            assert slot.active_parent_capability_keys == ["courier_delivery", "store_collection"]
            slot.status = "confirmed"
            slot.canonical_value = "weekly_schedule"
            parent_by_identity["courier option"].canonical_value = "no"
            expand_capability_requirements(db, project.id)
            assert slot.applicability == "applicable"
            assert slot.active_parent_capability_keys == ["store_collection"]
            assert slot.status == "confirmed" and slot.canonical_value == "weekly_schedule"
            parent_by_identity["collection option"].canonical_value = "no"
            expand_capability_requirements(db, project.id)
            assert slot.applicability == "not_applicable"
            assert slot.active_parent_capability_keys == []
            assert slot.parent_capability_keys == ["courier_delivery", "store_collection"]
            parent_by_identity["courier option"].canonical_value = "yes"
            expand_capability_requirements(db, project.id)
            assert slot.applicability == "applicable"
            assert slot.status == "confirmed" and slot.canonical_value == "weekly_schedule"
            db.commit()

    assert results[0] == results[1]
    assert results[0] == (
        "applicable", ["courier_delivery"], ["courier_delivery"]
    )
    engine.dispose()


def test_partial_activation_conditions_preserve_any_vs_all_semantics(monkeypatch):
    condition = ActivationCondition(
        decision_identity="known setting", operator="equals", value="yes"
    )
    missing_condition = ActivationCondition(
        decision_identity="future setting", operator="equals", value="yes"
    )
    shared_slot = SimpleNamespace(
        identity="conditional follow-up", title="Conditional follow-up",
        description="A follow-up decision.", category="general", importance="medium",
        decision_owner="client",
    )

    def capability(mode):
        return SimpleNamespace(
            key=f"mode_{mode}", label=f"Mode {mode}", aliases=[], activation_mode=mode,
            activation_conditions=[condition, missing_condition],
            generated_requirement_slots=[shared_slot],
        )

    engine = _database()
    with Session(engine) as db:
        project = Project(name="Partial activation conditions")
        db.add(project)
        db.flush()
        decision = Requirement(
            project_id=project.id, identity_key="known setting", title="Known setting",
            description="", category="general", status="confirmed", importance="medium",
            decision_owner="client", evidence=[], canonical_value="yes", origin="client",
            disposition="included", review_state="clear",
        )
        db.add(decision)
        db.flush()
        monkeypatch.setattr(
            "app.services.discovery.CAPABILITY_REGISTRY",
            SimpleNamespace(capabilities=[capability("any"), capability("all")]),
        )

        result = expand_capability_requirements(db, project.id)
        derived = db.scalar(select(Requirement).where(
            Requirement.project_id == project.id,
            Requirement.identity_key == "conditional follow up",
        ))
        assert result.active_capabilities == ("mode_any",)
        assert derived.applicability == "applicable"
    engine.dispose()


def test_explicit_capability_evidence_activates_only_its_own_reviewed_followups():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Description to image test")
        db.add(project)
        db.flush()
        quote = "describe a sticker and have the app create it"
        requirement = Requirement(
            project_id=project.id,
            identity_key="sticker generation",
            title="Sticker generation",
            description="Create stickers from a written description.",
            category="creative",
            status="confirmed",
            importance="high",
            decision_owner="client",
            evidence=[{"quote": quote}],
            origin="ai",
            disposition="included",
            review_state="clear",
        )
        db.add(requirement)
        db.flush()

        result = expand_capability_requirements(db, project.id)
        children = [
            row for row in db.scalars(
                select(Requirement).where(Requirement.project_id == project.id)
            ).all()
            if "image_generation" in (row.parent_capability_keys or [])
        ]

        assert "image_generation" in result.active_capabilities
        assert {row.identity_key for row in children} == {
            "generated image style",
            "review generated image",
        }
        assert all(row.applicability == "applicable" for row in children)
        assert all(row.parent_requirement_ids == [requirement.id] for row in children)
    engine.dispose()


def test_manual_sticker_editing_activates_plain_language_followups_only_when_selected():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Manual sticker workflow test")
        db.add(project)
        db.flush()
        decision = Requirement(
            project_id=project.id,
            identity_key="image editing approach",
            title="Image editing approach",
            description="How people create stickers.",
            category="creative",
            status="missing",
            importance="high",
            decision_owner="client",
            evidence=[],
            origin="rule_derived",
            disposition="included",
            review_state="clear",
        )
        db.add(decision)
        db.flush()

        conditional = expand_capability_requirements(db, project.id)
        children = [
            row for row in db.scalars(
                select(Requirement).where(Requirement.project_id == project.id)
            ).all()
            if "manual_image_editing" in (row.parent_capability_keys or [])
        ]
        assert "manual_image_editing" not in conditional.active_capabilities
        assert {row.identity_key for row in children} == {
            "sticker editing tool",
            "sticker saving behavior",
        }
        assert all(row.applicability == "conditional" for row in children)

        decision.status = "confirmed"
        decision.canonical_value = "manual_editing"
        decision.description = "People upload and manually edit images."
        applicable = expand_capability_requirements(db, project.id)
        children = [
            row for row in db.scalars(
                select(Requirement).where(Requirement.project_id == project.id)
            ).all()
            if "manual_image_editing" in (row.parent_capability_keys or [])
        ]
        assert "manual_image_editing" in applicable.active_capabilities
        assert all(row.applicability == "applicable" for row in children)

        question_rows = [
            {
                "id": row.id,
                "title": row.title,
                "description": row.description,
                "category": row.category,
                "identity_key": row.identity_key,
                "status": row.status,
                "applicability": row.applicability,
                "importance": row.importance,
                "disposition": row.disposition,
            }
            for row in children
        ]
        questions = build_questions(
            AnalysisCandidate(),
            question_rows,
            question_templates=[
                item.model_dump(mode="json")
                for item in QUESTION_TEMPLATE_REGISTRY.templates
            ],
        )
        assert {question["text"] for question in questions} == {
            "What should people be able to change when they edit a sticker?",
            "After someone finishes a sticker, where should they be able to find it?",
        }
        assert next(q for q in questions if q["question_type"] == "multiple_choice")["options"]

        stable_ids = {row.identity_key: row.id for row in children}
        decision.canonical_value = "generated_from_description"
        expand_capability_requirements(db, project.id)
        inactive = [
            row for row in db.scalars(
                select(Requirement).where(Requirement.project_id == project.id)
            ).all()
            if row.identity_key in stable_ids
        ]
        assert {row.identity_key: row.id for row in inactive} == stable_ids
        assert all(row.applicability == "not_applicable" for row in inactive)
    engine.dispose()


def test_explicitly_excluded_capability_does_not_activate_generation_component_rules():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="No generation test")
        db.add(project)
        db.flush()
        db.add(Requirement(
            project_id=project.id,
            identity_key="sticker generation",
            title="Sticker generation",
            description="Do not generate stickers from a written description.",
            category="creative",
            status="confirmed",
            importance="high",
            decision_owner="client",
            evidence=[{"quote": "do not generate stickers from a written description"}],
            origin="ai",
            disposition="excluded",
            review_state="clear",
        ))
        db.flush()

        result = expand_capability_requirements(db, project.id)
        derived = db.scalars(
            select(Requirement).where(Requirement.project_id == project.id)
        ).all()

        assert "image_generation" not in result.active_capabilities
        assert len(derived) == 1
    engine.dispose()


def test_conditional_decisions_do_not_become_questions_or_readiness_items():
    engine = _database()
    with Session(engine) as db:
        project = Project(name="Conditional readiness test")
        db.add(project)
        db.flush()
        _decision(db, project, None, status="missing")
        expand_capability_requirements(db, project.id)
        children = _children(db, project)
        question_rows = [
            {
                "id": row.id,
                "title": row.title,
                "description": row.description,
                "category": row.category,
                "identity_key": row.identity_key,
                "status": row.status,
                "applicability": row.applicability,
                "importance": row.importance,
                "disposition": row.disposition,
            }
            for row in children
        ]
        questions = build_questions(
            AnalysisCandidate(),
            question_rows,
            question_templates=[
                item.model_dump(mode="json")
                for item in QUESTION_TEMPLATE_REGISTRY.templates
            ],
        )
        readiness = project_readiness(db, project)

        assert questions == []
        assert readiness["requirement_completeness"] == 0.0
        assert readiness["architecture_readiness"] is None
        assert readiness["development_ready"] is False
    engine.dispose()
