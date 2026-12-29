"""Document services. All subordinate lookups require a checked document."""

from dataclasses import dataclass
from sqlalchemy import select
from wamith_data import schema as t
from wamith_data.library import access, available, put
from wamith_data.storage import Store, lock
from .core import event, query
from .roles import catalog


@dataclass(frozen=True)
class Library:
    c: object
    user: object
    trace: str

    def audit(self, action, reference, reason=""):
        event(self.c, self.user.id, action, reference, self.trace, reason=reason)

    def search(self, term="", deleted=False, reason=""):
        if reason and self.user.role != "admin":
            raise PermissionError()
        d = t.document.c
        stmt = select(d.id, d.title, d.deleted).where(
            d.org == self.user.org, d.deleted == deleted, available()
        )
        if not reason:
            stmt = stmt.where(d.owner == self.user.id)
        if term:
            stmt = stmt.where(d.title.icontains(term, autoescape=True))
        rows = self.c.execute(stmt.order_by(d.title, d.id)).mappings().all()
        self.audit(
            "organization.list" if reason else "personal.list",
            "trash" if deleted else "library",
            reason,
        )
        return {"total": len(rows), "items": rows}

    def checked(self, key, action, reason="", edit=False, deleted=False):
        doc = access(
            self.c, self.user.id, key, edit=edit, include_deleted=deleted, reason=reason
        )
        self.audit(action, key, reason)
        return doc

    def details(self, key, reason=""):
        doc = self.checked(key, "document.read", reason)
        pages = query(
            self.c,
            "SELECT id,number FROM page WHERE document=:d ORDER BY number",
            d=key,
        ).all()
        jobs = query(
            self.c, "SELECT id,state FROM job WHERE document=:d ORDER BY id", d=key
        ).all()
        return dict(
            id=key,
            title=doc.title,
            pages=pages,
            jobs=jobs,
            editable=doc.owner == self.user.id,
        )

    def page(self, key, page, reason=""):
        self.checked(key, "page.read", reason)
        item = query(
            self.c, "SELECT number FROM page WHERE document=:d AND id=:p", p=page, d=key
        ).first()
        if not item:
            raise PermissionError()
        lines = query(
            self.c,
            """SELECT l.id,l.bounds,f.text,f.confidence FROM region r JOIN line l ON l.region=r.id
          LEFT JOIN first_reading f ON f.line=l.id WHERE r.page=:p AND r.document=:d
          ORDER BY r.position,l.position""",
            p=page,
            d=key,
        ).all()
        versions = query(
            self.c,
            """SELECT id,parent,provenance,body FROM revision
          WHERE page=:p AND document=:d ORDER BY id""",
            p=page,
            d=key,
        ).all()
        corrections = query(
            self.c,
            """SELECT c.revision,c.line,c.replacement FROM correction c
          JOIN revision r ON r.id=c.revision WHERE c.document=:d AND r.page=:p""",
            p=page,
            d=key,
        ).all()
        return dict(
            page=page,
            number=item.number,
            lines=lines,
            versions=versions,
            corrections=corrections,
        )

    def save(self, key, page, body, token, parent=None):
        doc = self.checked(key, "version.add", edit=True)
        lock(self.c, "version/" + key + "/" + token)
        found = query(
            self.c,
            "SELECT id,body,author,page,parent FROM revision WHERE document=:d AND token=:t",
            d=key,
            t=token,
        ).first()
        if found:
            if (found.page, found.author, found.body, found.parent) != (
                page,
                self.user.id,
                body,
                parent,
            ):
                raise ValueError("conflicting operation")
            return found.id
        if not query(
            self.c, "SELECT id FROM page WHERE id=:p AND document=:d", p=page, d=key
        ).first():
            raise PermissionError()
        if (
            parent
            and not query(
                self.c,
                "SELECT id FROM revision WHERE page=:p AND id=:v AND document=:d",
                p=page,
                d=key,
                v=parent,
            ).first()
        ):
            raise PermissionError()
        return put(
            self.c,
            t.revision,
            document=key,
            org=doc.org,
            page=page,
            author=self.user.id,
            body=body,
            token=token,
            parent=parent,
            provenance="connected",
        )

    def compare(self, key, page, reason=""):
        if self.user.role not in ("admin", "premium"):
            raise PermissionError()
        data = self.page(key, page, reason)
        self.audit("page.compare", key, reason)
        return {
            "models": catalog(self.c, self.user),
            "reading": [line.text for line in data["lines"]],
            "versions": data["versions"],
        }

    def original(self, key, reason=""):
        self.audit("original.read", key, reason)
        return Store().open_original(self.c, self.user.id, key, reason)
