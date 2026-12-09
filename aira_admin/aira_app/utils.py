import os
import threading
from datetime import datetime
from django.conf import settings
from django.utils import timezone
from openpyxl import Workbook, load_workbook

_LOG_LOCK = threading.Lock()


def get_log_file_path() -> str:
    return os.path.join(settings.BASE_DIR, "aira_query_log.xlsx")


def log_interaction_to_excel(user_query: str, matched_query: str, answer: str):
    """
    Append one interaction row [Timestamp, User Query, Matched Query, AIRA Answer]
    to aira_query_log.xlsx in a thread-safe manner.
    """
    log_path = get_log_file_path()
    timestamp = timezone.now().strftime("%Y-%m-%d %H:%M:%S")

    with _LOG_LOCK:
        if os.path.exists(log_path):
            wb = load_workbook(log_path)
            ws = wb.active
        else:
            wb = Workbook()
            ws = wb.active
            ws.title = "AIRA Logs"
            ws.append(["Timestamp", "User Query", "Matched Query", "AIRA Answer"])

        ws.append([timestamp, user_query or "", matched_query or "", answer or ""])
        wb.save(log_path)


def load_logs_from_excel():
    """
    Read all rows from aira_query_log.xlsx and return a list of dicts:
    {
      'timestamp': datetime,
      'user_query': str,
      'matched_query': str,
      'answer': str,
      'matched': bool
    }
    """
    log_path = get_log_file_path()
    if not os.path.exists(log_path):
        return []

    with _LOG_LOCK:
        wb = load_workbook(log_path, read_only=True, data_only=True)
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
        wb.close()

    if len(rows) <= 1:
        return []

    logs = []
    for r in rows[1:]:
        if not r or len(r) < 4:
            continue
        ts_val, user_q, matched_q, answer = r[0], r[1], r[2], r[3]

        if isinstance(ts_val, datetime):
            ts = ts_val
        else:
            try:
                ts = datetime.strptime(str(ts_val).strip(), "%Y-%m-%d %H:%M:%S")
            except Exception:
                continue

        user_q = str(user_q) if user_q is not None else ""
        matched_q = str(matched_q) if matched_q is not None else ""
        answer = str(answer) if answer is not None else ""

        logs.append({
            "timestamp": ts,
            "user_query": user_q,
            "matched_query": matched_q,
            "answer": answer,
            "matched": bool(matched_q.strip()),
        })

    return logs
