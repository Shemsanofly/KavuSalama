from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import User
from app.schemas.auth import normalize_phone


def find_user_by_identifier(db: Session, identifier: str) -> User | None:
    ident = identifier.strip()
    conditions = [User.email == ident.lower()]
    try:
        phone = normalize_phone(ident)
        if phone:
            conditions.append(User.phone == phone)
    except ValueError:
        pass
    return db.scalar(select(User).where(or_(*conditions)))
