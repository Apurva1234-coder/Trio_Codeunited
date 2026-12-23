"""Recalculate persisted architecture graphs after the dependency migration."""

import argparse

from sqlalchemy import select

from app.database import SessionLocal
from app.models import Project
from app.services.architecture import resolve_project_architecture
from app.services.project_state import record_project_change


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", help="Limit reconciliation to one project ID")
    parser.add_argument("--apply", action="store_true", help="Commit changes to the database")
    args = parser.parse_args()
    with SessionLocal() as db:
        query = select(Project)
        if args.project:
            query = query.where(Project.id == args.project)
        projects = db.scalars(query).all()
        if args.project and not projects:
            parser.error("Project was not found")
        for project in projects:
            changed, ids = resolve_project_architecture(db, project)
            db.flush()
            if changed:
                record_project_change(
                    db, project, origin="system", operation_type="architecture_recalculated",
                    affected_ids=ids, summary="Recalculated evidence-based dependency relationships.",
                )
            print(f"{project.id}: {len(ids)} changed records")
        if args.apply:
            db.commit()
        else:
            db.rollback()


if __name__ == "__main__":
    main()
