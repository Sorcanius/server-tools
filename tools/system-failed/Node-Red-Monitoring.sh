python3 -u - <<'PY'
import sqlite3
import time
from datetime import datetime

path = "/var/lib/node-red/outbox/outbox.sqlite"
interval = 10
previous = {}
previous_time = None

def age(timestamp):
    if timestamp is None:
        return "-"
    s = max(0, int(time.time() - timestamp / 1000))
    return f"{s // 3600:02}:{s % 3600 // 60:02}:{s % 60:02}"

while True:
    db = None

    try:
        now_ms = int(time.time() * 1000)
        since_ms = now_ms - 60000

        db = sqlite3.connect(
            f"file:{path}?mode=ro",
            uri=True,
            timeout=2
        )

        db.execute("PRAGMA query_only = ON")
        db.execute("BEGIN")

        rows = db.execute("""
            SELECT
                q.sink,
                q.queued,
                COALESCE(c.consecutive_failures, 0),
                c.last_success_at,
                c.last_failure_at,
                COALESCE(c.manually_paused, 0),
                c.paused_until,
                c.last_error
            FROM outbox_queue_counts q
            LEFT JOIN outbox_sink_controls c
                ON c.sink = q.sink
            ORDER BY q.sink
        """).fetchall()

        delivered = dict(db.execute("""
            SELECT sink, COUNT(*)
            FROM outbox_jobs
            WHERE state = 'delivered'
              AND delivered_at >= ?
            GROUP BY sink
        """, (since_ms,)).fetchall())

        dead_recent = dict(db.execute("""
            SELECT sink, COUNT(*)
            FROM dead_letter_jobs
            WHERE failed_at >= ?
            GROUP BY sink
        """, (since_ms,)).fetchall())

        leased = {
            sink: (count, expired)
            for sink, count, expired in db.execute("""
                SELECT
                    sink,
                    COUNT(*),
                    SUM(CASE WHEN lease_until <= ?
                             THEN 1 ELSE 0 END)
                FROM outbox_jobs
                WHERE state = 'leased'
                GROUP BY sink
            """, (now_ms,))
        }

        db.close()
        db = None

        now = time.monotonic()

        print("\033[2J\033[H", end="")
        print("=== OUTBOX LIVE MONITORING ===")
        print(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        print()

        total = 0
        total_delivered = 0
        total_leased = 0
        total_dead = 0
        total_delta = 0

        for sink, queued, failures, success, failure, paused, until, error in rows:

            active, expired = leased.get(sink, (0, 0))
            success_rate = delivered.get(sink, 0)
            dead_rate = dead_recent.get(sink, 0)

            total += queued
            total_delivered += success_rate
            total_leased += active
            total_dead += dead_rate

            rate = "-"

            if sink in previous and previous_time is not None:
                elapsed = now - previous_time
                delta = queued - previous[sink]
                total_delta += delta
                rate = f"{delta * 60 / elapsed:+.1f}/min"

            auto_paused = (
                until is not None and until > now_ms
            )

            print(f"=== {sink} ===")
            print(f"Queue-Bestand:        {queued:>10}")
            print(f"Nettoveränderung:     {rate:>10}")
            print(f"Zugestellt / 60s:     {success_rate:>10}")
            print(f"In Verarbeitung:     {active:>10}")
            print(f"Abgelaufene Leases:   {expired:>10}")
            print(f"Dead Letter / 60s:    {dead_rate:>10}")
            print(f"Fehler in Folge:      {failures:>10}")
            print(f"Letzter Erfolg vor:   {age(success):>10}")
            print(f"Letzter Fehler vor:   {age(failure):>10}")
            print(f"Manuell pausiert:     {'JA' if paused else 'NEIN':>10}")
            print(f"Automatisch pausiert: {'JA' if auto_paused else 'NEIN':>10}")
            print(f"Letzter Fehler:       {(error or '-')[:160]}")
            print()

        print("=== GESAMT ===")
        print(f"Queue-Bestand:        {total:>10}")
        print(f"Zugestellt / 60s:     {total_delivered:>10}")
        print(f"In Verarbeitung:     {total_leased:>10}")
        print(f"Dead Letter / 60s:    {total_dead:>10}")

        if previous_time is not None:
            rate = total_delta * 60 / (now - previous_time)
            print(f"Nettoveränderung:     {rate:>+10.1f}/min")

        previous = {row[0]: row[1] for row in rows}
        previous_time = now

    except sqlite3.Error as e:
        print(f"SQLite-Abfrage fehlgeschlagen: {e}")

    finally:
        if db is not None:
            db.close()

    time.sleep(interval)
PY
