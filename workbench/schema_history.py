"""Successful portal SQL copied to the user's connected Oracle schema."""
import oracledb
from concurrent.futures import ThreadPoolExecutor
from functools import wraps
from threading import RLock
from .password_privacy import redact_text

TABLE = 'PORTAL_SQL_HISTORY'
COLUMNS = {'HISTORY_ID', 'EXECUTED_AT', 'PORTAL_USER', 'EXECUTION_SOURCE', 'SQL_TEXT', 'DURATION_MS', 'ROW_COUNT'}
WARNING = 'SQL succeeded, but its schema history could not be saved to PORTAL_SQL_HISTORY.'
CREATE_SQL = """CREATE TABLE PORTAL_SQL_HISTORY (
    HISTORY_ID NUMBER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    EXECUTED_AT TIMESTAMP WITH TIME ZONE DEFAULT SYSTIMESTAMP NOT NULL,
    PORTAL_USER VARCHAR2(150 CHAR),
    EXECUTION_SOURCE VARCHAR2(20 CHAR) NOT NULL,
    SQL_TEXT CLOB NOT NULL,
    DURATION_MS NUMBER,
    ROW_COUNT NUMBER
)"""


def _code(error):
    return getattr(error.args[0], 'code', None) if error.args else None


def ensure_history_table(connection):
    """Called on a new login connection or a dedicated history connection only."""
    with connection.cursor() as cursor:
        cursor.execute('SELECT 1 FROM user_tables WHERE table_name = :name', name=TABLE)
        if cursor.fetchone() is None:
            try:
                cursor.execute(CREATE_SQL)
            except Exception as error:
                if _code(error) != 955:
                    raise
                # Another login may have created it. Never accept a name collision
                # with a view or another object, or replace an existing object.
                cursor.execute('SELECT 1 FROM user_tables WHERE table_name = :name', name=TABLE)
                if cursor.fetchone() is None:
                    raise
        cursor.execute('SELECT column_name FROM user_tab_columns WHERE table_name = :name', name=TABLE)
        if not COLUMNS.issubset({row[0] for row in cursor.fetchall()}):
            raise ValueError('PORTAL_SQL_HISTORY already exists with an incompatible structure.')


_warmup_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix='schema-history-warm')


def _serialized(method):
    @wraps(method)
    def locked(self, *args, **kwargs):
        with self._connection_lock:
            return method(self, *args, **kwargs)
    return locked


def start_history_warmup(session, opener):
    # Opening is asynchronous; actual history inserts remain synchronous/durable.
    recorder = SchemaHistoryRecorder(session['settings'], '', '', opener)
    recorder.table_verified = session.get('status', {}).get('schemaHistoryTable') == TABLE
    session['schema_history_recorder'] = recorder
    try:
        _warmup_executor.submit(recorder.warm)
    except Exception:
        # A shutting-down executor must not turn a successful login into failure.
        recorder.close()
    return recorder


class SchemaHistoryRecorder:
    """Reuse a dedicated history connection, never the learner transaction."""
    def __init__(self, settings, username, source, opener):
        self._connection_lock = RLock()
        self._warmup_cancelled = False
        self.settings = settings
        self.username = username
        self.source = source
        self.opener = opener
        self.connection = None
        self.warning = ''
        self.unavailable = False
        self.table_verified = False

    def _prepare_connection(self):
        if self.connection is not None:
            return
        if not all(self.settings.get(key) for key in ('user', 'password', 'connectString')):
            raise ValueError('No schema credentials available.')
        self.connection = self.opener(self.settings)
        if not self.table_verified:
            ensure_history_table(self.connection)
            self.table_verified = True
        self.connection.autocommit = True

    @_serialized
    def warm(self):
        if self._warmup_cancelled:
            return
        try:
            self._prepare_connection()
        except Exception:
            # Retry through the normal recording path; login remains successful.
            self.table_verified = False
            self.close()

    @_serialized
    def begin_request(self, username, source):
        self.username, self.source = username, source
        self.warning = ''
        if self.connection is not None:
            try:
                healthy = self.connection.is_healthy()
            except Exception:
                healthy = False
            if self.unavailable or not healthy:
                self.close()
        self.unavailable = False

    @_serialized
    def record(self, sql, duration_ms, row_count):
        if self.unavailable:
            return
        try:
            self._prepare_connection()
            text = redact_text(str(sql), bare_token=True)
            with self.connection.cursor() as cursor:
                # Bind short text directly into the CLOB column; avoid a temporary
                # LOB locator and its additional round trips for ordinary SQL.
                cursor.setinputsizes(sql_text=4000 if len(text.encode('utf-8')) <= 4000 else oracledb.DB_TYPE_CLOB)
                cursor.execute("""INSERT INTO PORTAL_SQL_HISTORY
                    (PORTAL_USER, EXECUTION_SOURCE, SQL_TEXT, DURATION_MS, ROW_COUNT)
                    VALUES (:portal_user, :source, :sql_text, :duration_ms, :row_count)""",
                    portal_user=str(self.username)[:150], source=self.source,
                    sql_text=text,
                    duration_ms=max(0, duration_ms), row_count=max(0, row_count))
        except Exception:
            self.warning = WARNING
            self.unavailable = True
            self.table_verified = False
            if self.connection is not None:
                try:
                    self.connection.rollback()
                except Exception:
                    pass

    @_serialized
    def close(self):
        self._warmup_cancelled = True
        if self.connection is not None:
            try:
                self.connection.close()
            except Exception:
                pass
            self.connection = None
