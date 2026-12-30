"""MySQL persistence for SportTrack sessions via SQLAlchemy.

Connects to a MySQL Server instance using ``mysql+pymysql://...`` configured
via ``SPORTTRACK_DATABASE_URL`` or ``MYSQL_HOST`` / ``MYSQL_PORT`` /
``MYSQL_USER`` / ``MYSQL_PASSWORD`` / ``MYSQL_DATABASE`` environment variables.
Does NOT import Streamlit. Dates remain ISO strings (YYYY-MM-DD) and durations
remain in minutes.
"""

from collections.abc import Iterable
import csv
import io
import os
from pathlib import Path
from typing import TextIO
from urllib.parse import quote_plus

from sqlalchemy import (
    Double,
    Engine,
    ForeignKey,
    Index,
    Integer,
    String,
    create_engine,
    delete,
    select,
)
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session as OrmSession, mapped_column

from src.models import Session
from src.validation import validate_session

CSV_FIELDNAMES: tuple[str, ...] = (
    "athlete",
    "date",
    "activity",
    "duration_min",
    "distance_km",
)

DEFAULT_CSV_PATH = Path("data/sessions.csv")


def _load_dotenv(env_path: Path | None = None) -> None:
    """Populate os.environ from a local .env file without overriding existing vars."""
    path = env_path or (Path(__file__).resolve().parent.parent / ".env")
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


def get_database_url(url: str | None = None) -> str:
    """Resolve the SQLAlchemy database URL for MySQL Server.

    Priority:
        1. Explicit ``url`` argument if provided.
        2. ``SPORTTRACK_DATABASE_URL`` environment variable.
        3. ``MYSQL_HOST``, ``MYSQL_PORT``, ``MYSQL_USER``, ``MYSQL_PASSWORD``,
           ``MYSQL_DATABASE`` environment variables (defaulting to
           ``root@localhost:3306/sporttrack``).
    """
    _load_dotenv()
    if url:
        return url
    env_url = os.getenv("SPORTTRACK_DATABASE_URL")
    if env_url:
        return env_url

    host = os.getenv("MYSQL_HOST", "localhost")
    port = os.getenv("MYSQL_PORT", "3306")
    user = quote_plus(os.getenv("MYSQL_USER", "root"))
    password = os.getenv("MYSQL_PASSWORD", "")
    database = os.getenv("MYSQL_DATABASE", "sporttrack")
    auth = f"{user}:{quote_plus(password)}" if password else user
    return f"mysql+pymysql://{auth}@{host}:{port}/{database}?charset=utf8mb4"


DEFAULT_DB_URL = get_database_url()
DEFAULT_SESSIONS_PATH = DEFAULT_DB_URL


class Base(DeclarativeBase):
    """SQLAlchemy declarative base for SportTrack tables."""


class UserRow(Base):
    """ORM mapping for the MySQL ``users`` table."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)


class SessionRow(Base):
    """ORM mapping for the MySQL ``sessions`` table."""

    __tablename__ = "sessions"
    __table_args__ = (Index("idx_sessions_date_athlete", "date", "athlete"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    athlete: Mapped[str] = mapped_column(String(100), nullable=False)
    date: Mapped[str] = mapped_column(String(10), nullable=False)
    activity: Mapped[str] = mapped_column(String(50), nullable=False)
    duration_min: Mapped[float] = mapped_column(Double, nullable=False)
    distance_km: Mapped[float] = mapped_column(Double, nullable=False)


def _create_db_engine(url: str | None = None) -> Engine:
    """Create a SQLAlchemy Engine for the target MySQL Server."""
    return create_engine(get_database_url(url), future=True, pool_pre_ping=True)


def init_db(url: str | None = None, *, engine: Engine | None = None) -> str:
    """Create the ``sessions`` table in MySQL if it does not already exist.

    Args:
        url: Optional SQLAlchemy database URL.
        engine: Optional pre-configured SQLAlchemy Engine.

    Returns:
        Database URL string (or engine URL) used.
    """
    owns_engine = engine is None
    db_engine = engine or _create_db_engine(url)
    try:
        Base.metadata.create_all(db_engine)
    except SQLAlchemyError as exc:
        raise ValueError(f"Could not initialize MySQL database: {exc}") from exc
    finally:
        if owns_engine:
            db_engine.dispose()
    return str(db_engine.url)


def _ensure_users(orm_session: OrmSession, names: Iterable[str]) -> dict[str, int]:
    """Ensure all given user names exist in ``users`` and return name -> id map."""
    clean_names = sorted({name.strip() for name in names if name.strip()})
    existing_rows = orm_session.scalars(select(UserRow)).all()
    user_map = {row.name: row.id for row in existing_rows}

    missing = [UserRow(name=name) for name in clean_names if name not in user_map]
    if missing:
        orm_session.add_all(missing)
        orm_session.flush()
        for row in missing:
            user_map[row.name] = row.id
    return user_map


def load_users(url: str | None = None, *, engine: Engine | None = None) -> list[str]:
    """Load all registered user names from the MySQL ``users`` table.

    Args:
        url: Optional SQLAlchemy database URL.
        engine: Optional pre-configured SQLAlchemy Engine.

    Returns:
        Sorted list of user names.
    """
    owns_engine = engine is None
    db_engine = engine or _create_db_engine(url)
    try:
        Base.metadata.create_all(db_engine)
        with OrmSession(db_engine) as orm_session:
            names = orm_session.scalars(
                select(UserRow.name).order_by(UserRow.name.asc())
            ).all()
        return [str(name) for name in names]
    except SQLAlchemyError as exc:
        raise ValueError(f"Could not load users from MySQL: {exc}") from exc
    finally:
        if owns_engine:
            db_engine.dispose()


def add_user(
    name: str,
    url: str | None = None,
    *,
    engine: Engine | None = None,
) -> str:
    """Create a new user in the MySQL ``users`` table.

    Args:
        name: Display name of the user/athlete.
        url: Optional SQLAlchemy database URL.
        engine: Optional pre-configured SQLAlchemy Engine.

    Returns:
        Normalized user name.

    Raises:
        ValueError: If name is empty or already exists.
    """
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Le nom de l'utilisateur ne peut pas être vide.")

    owns_engine = engine is None
    db_engine = engine or _create_db_engine(url)
    try:
        Base.metadata.create_all(db_engine)
        with OrmSession(db_engine) as orm_session:
            with orm_session.begin():
                existing = orm_session.scalar(
                    select(UserRow).where(UserRow.name == clean_name)
                )
                if existing is not None:
                    raise ValueError(f"L'utilisateur '{clean_name}' existe déjà.")
                orm_session.add(UserRow(name=clean_name))
        return clean_name
    except SQLAlchemyError as exc:
        raise ValueError(f"Could not add user to MySQL: {exc}") from exc
    finally:
        if owns_engine:
            db_engine.dispose()


def load_sessions(url: str | None = None, *, engine: Engine | None = None) -> list[Session]:
    """Load Session records from MySQL via SQLAlchemy.

    Args:
        url: Optional SQLAlchemy database URL.
        engine: Optional pre-configured SQLAlchemy Engine.

    Returns:
        List of Session instances ordered by date, athlete, and id.

    Raises:
        ValueError: If the MySQL query fails or numeric values are invalid.
    """
    owns_engine = engine is None
    db_engine = engine or _create_db_engine(url)
    try:
        Base.metadata.create_all(db_engine)
        with OrmSession(db_engine) as orm_session:
            stmt = select(SessionRow).order_by(
                SessionRow.date.asc(),
                SessionRow.athlete.asc(),
                SessionRow.id.asc(),
            )
            rows = orm_session.scalars(stmt).all()
    except SQLAlchemyError as exc:
        raise ValueError(f"Could not load sessions from MySQL: {exc}") from exc
    finally:
        if owns_engine:
            db_engine.dispose()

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
    url: str | None = None,
    *,
    validate: bool = False,
    engine: Engine | None = None,
) -> str:
    """Replace all rows in the MySQL ``sessions`` table atomically.

    Args:
        sessions: Iterable of Session instances to persist.
        url: Optional SQLAlchemy database URL.
        validate: If True, validate each session with ``validate_session`` first.
        engine: Optional pre-configured SQLAlchemy Engine.

    Returns:
        Database URL string used.
    """
    session_list = list(sessions)
    if validate:
        for session in session_list:
            validate_session(session)

    owns_engine = engine is None
    db_engine = engine or _create_db_engine(url)
    try:
        Base.metadata.create_all(db_engine)
        with OrmSession(db_engine) as orm_session:
            with orm_session.begin():
                user_map = _ensure_users(
                    orm_session, (session.athlete for session in session_list)
                )
                orm_session.execute(delete(SessionRow))
                orm_session.add_all(
                    [
                        SessionRow(
                            user_id=user_map.get(session.athlete),
                            athlete=session.athlete,
                            date=session.date,
                            activity=session.activity,
                            duration_min=float(session.duration_min),
                            distance_km=float(session.distance_km),
                        )
                        for session in session_list
                    ]
                )
    except SQLAlchemyError as exc:
        raise ValueError(f"Could not save sessions to MySQL: {exc}") from exc
    finally:
        if owns_engine:
            db_engine.dispose()

    return str(db_engine.url)


def parse_csv_sessions(csv_source: str | Path | TextIO) -> list[Session]:
    """Parse and validate Session records from a CSV file path or text stream.

    Args:
        csv_source: File path or readable text stream containing CSV rows.

    Returns:
        List of validated Session objects.

    Raises:
        FileNotFoundError: If a path is given and does not exist.
        ValueError: If required columns are missing or any row fails validation.
    """
    if isinstance(csv_source, (str, Path)):
        csv_path = Path(csv_source)
        if not csv_path.exists():
            raise FileNotFoundError(f"CSV file not found: {csv_path}")
        handle: TextIO = csv_path.open("r", encoding="utf-8", newline="")
        should_close = True
    else:
        handle = csv_source
        should_close = False

    try:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            return []

        missing = [col for col in CSV_FIELDNAMES if col not in reader.fieldnames]
        if missing:
            raise ValueError(f"CSV is missing required columns: {missing}")

        parsed: list[Session] = []
        for row_num, row in enumerate(reader, start=2):
            if not any((value or "").strip() for value in row.values()):
                continue
            try:
                duration_min = float(row["duration_min"])
                distance_km = float(row["distance_km"])
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"Invalid numeric value at CSV row {row_num}: {row!r}"
                ) from exc

            session = Session(
                athlete=row["athlete"].strip(),
                date=row["date"].strip(),
                activity=row["activity"].strip(),
                duration_min=duration_min,
                distance_km=distance_km,
            )
            validate_session(session)
            parsed.append(session)
        return parsed
    finally:
        if should_close:
            handle.close()


def import_csv_to_db(
    csv_source: str | Path | TextIO | bytes,
    url: str | None = None,
    *,
    replace: bool = False,
    engine: Engine | None = None,
) -> int:
    """Import validated sessions from a CSV into the MySQL ``sessions`` table.

    Args:
        csv_source: Path, text stream, or UTF-8 bytes of the CSV file.
        url: Optional SQLAlchemy database URL.
        replace: If True, replace existing database rows; otherwise append.
        engine: Optional pre-configured SQLAlchemy Engine.

    Returns:
        Number of imported sessions.
    """
    if isinstance(csv_source, bytes):
        text_stream: str | Path | TextIO = io.StringIO(csv_source.decode("utf-8-sig"))
    else:
        text_stream = csv_source

    imported = parse_csv_sessions(text_stream)

    owns_engine = engine is None
    db_engine = engine or _create_db_engine(url)
    try:
        Base.metadata.create_all(db_engine)
        with OrmSession(db_engine) as orm_session:
            with orm_session.begin():
                user_map = _ensure_users(
                    orm_session, (session.athlete for session in imported)
                )
                if replace:
                    orm_session.execute(delete(SessionRow))
                orm_session.add_all(
                    [
                        SessionRow(
                            user_id=user_map.get(session.athlete),
                            athlete=session.athlete,
                            date=session.date,
                            activity=session.activity,
                            duration_min=float(session.duration_min),
                            distance_km=float(session.distance_km),
                        )
                        for session in imported
                    ]
                )
    except SQLAlchemyError as exc:
        raise ValueError(f"Could not import CSV into MySQL: {exc}") from exc
    finally:
        if owns_engine:
            db_engine.dispose()

    return len(imported)


def load_csv_sessions(path: str | Path = DEFAULT_CSV_PATH) -> list[Session]:
    """Load Session records from a local CSV file without rejecting flagged rows."""
    csv_path = Path(path)
    if not csv_path.exists():
        return []

    sessions: list[Session] = []
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            return []
        missing = [col for col in CSV_FIELDNAMES if col not in reader.fieldnames]
        if missing:
            raise ValueError(f"CSV is missing required columns: {missing}")

        for row_num, row in enumerate(reader, start=2):
            if not any((value or "").strip() for value in row.values()):
                continue
            try:
                duration_min = float(row["duration_min"])
                distance_km = float(row["distance_km"])
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"Invalid numeric value at CSV row {row_num}: {row!r}"
                ) from exc
            sessions.append(
                Session(
                    athlete=row["athlete"].strip(),
                    date=row["date"].strip(),
                    activity=row["activity"].strip(),
                    duration_min=duration_min,
                    distance_km=distance_km,
                )
            )
    return sessions


def save_csv_sessions(
    sessions: Iterable[Session],
    path: str | Path = DEFAULT_CSV_PATH,
) -> Path:
    """Persist Session records to a local CSV file."""
    csv_path = Path(path)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDNAMES)
        writer.writeheader()
        for session in sessions:
            writer.writerow(
                {
                    "athlete": session.athlete,
                    "date": session.date,
                    "activity": session.activity,
                    "duration_min": session.duration_min,
                    "distance_km": session.distance_km,
                }
            )
    return csv_path


def export_sessions_csv(sessions: Iterable[Session]) -> bytes:
    """Serialize Session records to UTF-8 CSV bytes for download."""
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_FIELDNAMES)
    writer.writeheader()
    for session in sessions:
        writer.writerow(
            {
                "athlete": session.athlete,
                "date": session.date,
                "activity": session.activity,
                "duration_min": session.duration_min,
                "distance_km": session.distance_km,
            }
        )
    return buffer.getvalue().encode("utf-8")


def load_sessions_with_fallback(
    url: str | None = None,
    csv_path: str | Path = DEFAULT_CSV_PATH,
    *,
    engine: Engine | None = None,
) -> tuple[list[Session], list[str], str]:
    """Load sessions and users from MySQL, falling back to local CSV if unavailable.

    Returns:
        Tuple of ``(sessions, users, backend)`` where ``backend`` is
        ``"mysql"`` or ``"csv"``.
    """
    try:
        sessions = load_sessions(url, engine=engine)
        users = load_users(url, engine=engine)
        return sessions, users, "mysql"
    except ValueError:
        sessions = load_csv_sessions(csv_path)
        users = sorted({s.athlete for s in sessions})
        return sessions, users, "csv"


def save_sessions_with_fallback(
    sessions: Iterable[Session],
    url: str | None = None,
    csv_path: str | Path = DEFAULT_CSV_PATH,
    *,
    engine: Engine | None = None,
) -> str:
    """Save sessions to MySQL, or to local CSV if MySQL is unavailable.

    Returns:
        ``"mysql"`` or ``"csv"`` indicating where data was persisted.
    """
    session_list = list(sessions)
    try:
        save_sessions(session_list, url, engine=engine)
        return "mysql"
    except ValueError:
        save_csv_sessions(session_list, csv_path)
        return "csv"
