"""SQLAlchemy persistence for SportTrack sessions.

Provides ``init_db(path)``, ``load_sessions(path)``, and
``save_sessions(sessions, path)`` backed by SQLAlchemy (defaulting to SQLite
at ``data/sporttrack.db``) without importing Streamlit. Dates remain ISO strings
(YYYY-MM-DD) and durations remain in minutes.
"""

from collections.abc import Iterable
from pathlib import Path

from sqlalchemy import Engine, Float, Index, Integer, String, create_engine, delete, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session as OrmSession, mapped_column

from src.models import Session
from src.validation import validate_session

DEFAULT_DB_PATH = Path("data/sporttrack.db")
DEFAULT_SESSIONS_PATH = DEFAULT_DB_PATH


class Base(DeclarativeBase):
    """SQLAlchemy declarative base for SportTrack tables."""


class SessionRow(Base):
    """ORM mapping for the ``sessions`` table."""

    __tablename__ = "sessions"
    __table_args__ = (Index("idx_sessions_date_athlete", "date", "athlete"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    athlete: Mapped[str] = mapped_column(String, nullable=False)
    date: Mapped[str] = mapped_column(String, nullable=False)
    activity: Mapped[str] = mapped_column(String, nullable=False)
    duration_min: Mapped[float] = mapped_column(Float, nullable=False)
    distance_km: Mapped[float] = mapped_column(Float, nullable=False)


def _is_url(target: str | Path) -> bool:
    """Return True if target looks like a SQLAlchemy database URL."""
    return isinstance(target, str) and "://" in target


def _create_db_engine(target: str | Path) -> Engine:
    """Create a SQLAlchemy Engine for a file path or database URL."""
    if _is_url(target):
        return create_engine(str(target), future=True)
    db_path = Path(target)
    return create_engine(f"sqlite:///{db_path.as_posix()}", future=True)


def init_db(path: str | Path = DEFAULT_DB_PATH) -> Path | str:
    """Initialize the SQL database and create the ``sessions`` table if needed.

    Args:
        path: Path to the SQLite database file or a SQLAlchemy URL.

    Returns:
        Resolved ``Path`` for file-based SQLite, or the URL string.
    """
    if not _is_url(path):
        db_path = Path(path)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        resolved: Path | str = db_path.resolve()
    else:
        resolved = str(path)

    engine = _create_db_engine(path)
    try:
        Base.metadata.create_all(engine)
    finally:
        engine.dispose()
    return resolved


def load_sessions(path: str | Path = DEFAULT_DB_PATH) -> list[Session]:
    """Load Session records from the SQL database via SQLAlchemy.

    Records are intentionally not rejected by ``validate_session`` on load so
    that potentially inconsistent rows can still be inspected and flagged by
    ``src.consistency``.

    Args:
        path: Path to the SQLite database file or a SQLAlchemy URL.

    Returns:
        List of Session instances loaded from the ``sessions`` table.

    Raises:
        FileNotFoundError: If a file-based SQLite database does not exist.
        ValueError: If the database schema or numeric values are invalid.
    """
    if not _is_url(path):
        db_path = Path(path)
        if not db_path.exists():
            raise FileNotFoundError(f"Sessions database not found: {db_path}")

    engine = _create_db_engine(path)
    try:
        with OrmSession(engine) as orm_session:
            stmt = select(SessionRow).order_by(
                SessionRow.date.asc(),
                SessionRow.athlete.asc(),
                SessionRow.id.asc(),
            )
            rows = orm_session.scalars(stmt).all()
    except SQLAlchemyError as exc:
        raise ValueError(f"Could not read sessions from database {path}: {exc}") from exc
    finally:
        engine.dispose()

    sessions: list[Session] = []
    for row_num, row in enumerate(rows, start=1):
        try:
            dur = float(row.duration_min)
            dist = float(row.distance_km)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"Invalid numeric value at SQL row {row_num}: "
                f"{row.duration_min!r}, {row.distance_km!r}"
            ) from exc

        sessions.append(
            Session(
                athlete=str(row.athlete).strip(),
                date=str(row.date).strip(),
                activity=str(row.activity).strip(),
                duration_min=dur,
                distance_km=dist,
            )
        )

    return sessions


def save_sessions(
    sessions: Iterable[Session],
    path: str | Path = DEFAULT_DB_PATH,
    *,
    validate: bool = False,
) -> Path | str:
    """Save Session records atomically to the SQL database via SQLAlchemy.

    Args:
        sessions: Iterable of Session instances to persist.
        path: Destination SQLite database file path or SQLAlchemy URL.
        validate: If True, validate each session with ``validate_session`` first.

    Returns:
        Resolved ``Path`` for file-based SQLite, or the URL string.
    """
    session_list = list(sessions)
    if validate:
        for session in session_list:
            validate_session(session)

    resolved = init_db(path)
    engine = _create_db_engine(path)
    try:
        with OrmSession(engine) as orm_session:
            with orm_session.begin():
                orm_session.execute(delete(SessionRow))
                orm_session.add_all(
                    [
                        SessionRow(
                            athlete=session.athlete,
                            date=session.date,
                            activity=session.activity,
                            duration_min=float(session.duration_min),
                            distance_km=float(session.distance_km),
                        )
                        for session in session_list
                    ]
                )
    finally:
        engine.dispose()

    return resolved
