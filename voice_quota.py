"""Reserve one allowance for each Gemini Live session start."""

import os
import sqlite3
from contextlib import closing
from pathlib import Path

SESSION_CAP = 25
COUNTER_OBJECT = "chalk-monitor/voice-sessions.txt"


def reserve_session() -> bool:
    bucket_name = os.getenv("CHALK_QUOTA_BUCKET", "").strip()
    if bucket_name:
        return _reserve_cloud_session(bucket_name)
    if os.getenv("K_SERVICE"):
        raise RuntimeError("Cloud Run requires CHALK_QUOTA_BUCKET.")
    path = os.getenv("CHALK_QUOTA_DB") or str(Path(__file__).with_name("voice-quota.sqlite3"))
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS voice_quota "
            "(id INTEGER PRIMARY KEY CHECK (id = 1), used INTEGER NOT NULL)"
        )
        db.execute("INSERT OR IGNORE INTO voice_quota VALUES (1, 0)")
        reservation = db.execute(
            "UPDATE voice_quota SET used = used + 1 WHERE id = 1 AND used < ?",
            (SESSION_CAP,),
        )
        return reservation.rowcount == 1


def _reserve_cloud_session(bucket_name: str) -> bool:
    from google.api_core.exceptions import NotFound, PreconditionFailed
    from google.cloud import storage

    client = storage.Client()
    try:
        bucket = client.bucket(bucket_name)
        for _ in range(4):
            counter = bucket.blob(COUNTER_OBJECT)
            try:
                counter.reload(timeout=3, retry=None)
            except NotFound:
                generation, used = 0, 0
            else:
                generation = counter.generation
                try:
                    used = int(counter.download_as_text(
                        if_generation_match=generation, timeout=3, retry=None,
                    ))
                except (NotFound, PreconditionFailed):
                    continue
            if used < 0:
                raise ValueError("Voice session counter is invalid.")
            if used >= SESSION_CAP:
                return False
            try:
                counter.upload_from_string(
                    str(used + 1), content_type="text/plain",
                    if_generation_match=generation, timeout=3, retry=None,
                )
                return True
            except PreconditionFailed:
                continue
        raise RuntimeError("Voice session counter was being updated concurrently.")
    finally:
        client.close()
