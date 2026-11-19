"""Read-only Oracle metadata for the portal's current database account."""
import logging
from collections import defaultdict
from django.contrib import admin
from django.db import connection, DatabaseError
from django.http import HttpResponseForbidden
from django.template.response import TemplateResponse
from django.utils import timezone
from django.views.decorators.http import require_GET

logger = logging.getLogger(__name__)


def storage_snapshot():
    with connection.cursor() as cursor:
        cursor.execute("SELECT USER FROM dual")
        account = cursor.fetchone()[0]
        cursor.execute("SELECT privilege FROM session_privs WHERE privilege = 'UNLIMITED TABLESPACE'")
        unrestricted = bool(cursor.fetchone())
        cursor.execute("SELECT tablespace_name, bytes, max_bytes FROM user_ts_quotas ORDER BY tablespace_name")
        quota_rows = cursor.fetchall()
        cursor.execute("""SELECT s.tablespace_name, s.segment_name, s.segment_type, s.bytes,
            COALESCE(l.table_name, i.table_name, s.segment_name), l.column_name
            FROM user_segments s
            LEFT JOIN user_lobs l ON s.segment_name = l.segment_name OR s.segment_name = l.index_name
            LEFT JOIN user_indexes i ON s.segment_name = i.index_name
            ORDER BY s.bytes DESC, s.segment_name""")
        segments = [dict(zip(("tablespace", "name", "type", "bytes", "table", "column"), row)) for row in cursor.fetchall()]
    quotas = []
    for name, used, limit in quota_rows:
        used = int(used or 0)
        unlimited = unrestricted or limit == -1
        percent = round(used * 100 / limit, 1) if not unlimited and limit and limit > 0 else None
        quotas.append(dict(name=name, used=used, limit=limit, unlimited=unlimited,
            remaining=None if unlimited else max(0, int(limit or 0) - used), percent=percent,
            meter=min(100, percent or 0),
            status="Unlimited" if unlimited else "Critical" if (limit or 0) <= used or (percent or 0) >= 95 else "Warning" if (percent or 0) >= 80 else "Healthy"))
    totals = defaultdict(int)
    for segment in segments:
        totals[segment["table"]] += int(segment["bytes"])
    tables = [dict(name=name, bytes=size) for name, size in sorted(totals.items(), key=lambda item: item[1], reverse=True)]
    return dict(account=account, quotas=quotas, unrestricted=unrestricted,
        total_allocated=sum(int(s["bytes"]) for s in segments),
        tables=tables[:25], segments=segments[:30], checked_at=timezone.now())


@require_GET
def storage_monitor(request):
    if not request.user.is_active or not request.user.is_staff or not request.user.is_superuser:
        return HttpResponseForbidden("Administrator access required.")
    context = {**admin.site.each_context(request), "title": "Database storage quota", "storage": None, "storage_error": ""}
    try:
        context["storage"] = storage_snapshot()
    except DatabaseError:
        logger.exception("Unable to read portal database storage metadata")
        context["storage_error"] = "Storage metadata could not be loaded. Check the database connection and try Refresh."
    return TemplateResponse(request, "admin/storage_monitor.html", context)
