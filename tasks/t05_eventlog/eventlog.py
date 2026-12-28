from datetime import datetime, timedelta
import os
import re
import sys

VALID_BUCKETS = {1, 2, 3, 4, 5, 6, 10, 12, 15, 20, 30, 60, 90, 120, 180, 240, 360, 480, 720, 1440}
LINE_RE = re.compile(
    r"^[ \t]*(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2})[ \t]*([|;\t])[ \t]*([A-Za-z][A-Za-z0-9_]*)(?:[ \t]*\2(.*))?$"
)
CODE_RE = re.compile(r"\bcode\s*=\s*\"?([A-Za-z0-9_-]+)\"?", re.IGNORECASE)

def fail_cli(msg: str) -> None:
    print(f"Ошибка: {msg}", file=sys.stderr)
    sys.exit(2)

def fail_file(msg: str) -> None:
    print(f"Ошибка: {msg}", file=sys.stderr)
    sys.exit(1)

def parse_cli(argv: list[str]) -> tuple[str, int, int]:
    if not argv:
        fail_cli("не указан путь к файлу журнала")
    filepath = None
    bucket = 60
    gap = 30
    seen_bucket = False
    seen_gap = False
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok == "--bucket":
            if seen_bucket or i + 1 >= len(argv):
                fail_cli("некорректный параметр --bucket")
            raw_b = argv[i + 1]
            if not raw_b.isdigit():
                fail_cli(f"некорректный размер интервала: {raw_b}")
            bucket = int(raw_b)
            if bucket not in VALID_BUCKETS:
                fail_cli(f"неподдерживаемый интервал: {bucket}")
            seen_bucket = True
            i += 2
        elif tok == "--gap":
            if seen_gap or i + 1 >= len(argv):
                fail_cli("некорректный параметр --gap")
            raw_g = argv[i + 1]
            if not raw_g.isdigit():
                fail_cli(f"некорректный порог --gap: {raw_g}")
            gap = int(raw_g)
            seen_gap = True
            i += 2
        elif tok.startswith("-"):
            fail_cli(f"неизвестный параметр: {tok}")
        else:
            if filepath is not None:
                fail_cli("указано более одного файла")
            filepath = tok
            i += 1
    if filepath is None:
        fail_cli("не указан путь к файлу")
    return filepath, bucket, gap

def fmt_int(n: int) -> str:
    return f"{n:,}".replace(",", " ")

def fmt_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} Б"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} КБ"
    return f"{num_bytes / (1024 * 1024):.1f} МБ"

def word_events(n: int) -> str:
    m100, m10 = n % 100, n % 10
    if 11 <= m100 <= 14:
        return "событий"
    if m10 == 1:
        return "событие"
    if m10 in (2, 3, 4):
        return "события"
    return "событий"

def word_errors(n: int) -> str:
    m100, m10 = n % 100, n % 10
    if 11 <= m100 <= 14:
        return "ошибок"
    if m10 == 1:
        return "ошибка"
    if m10 in (2, 3, 4):
        return "ошибки"
    return "ошибок"

def parse_stamp(raw_ts: str) -> datetime | None:
    norm = raw_ts.replace("T", " ")
    try:
        return datetime.strptime(norm, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
def floor_bucket(dt: datetime, bucket_min: int) -> datetime:
    mins_since_midnight = dt.hour * 60 + dt.minute
    start_min = (mins_since_midnight // bucket_min) * bucket_min
    return dt.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(minutes=start_min)

def fmt_bucket_range(b_start: datetime, bucket_min: int, multi_day: bool) -> str:
    b_end = b_start + timedelta(minutes=bucket_min)
    if multi_day:
        if b_end.date() == b_start.date() or (b_end.hour == 0 and b_end.minute == 0):
            end_part = f"{b_end:%H:%M}"
        else:
            end_part = f"{b_end:%Y-%m-%d %H:%M}"
        return f"{b_start:%Y-%m-%d %H:%M}–{end_part}"
    return f"{b_start:%H:%M}–{b_end:%H:%M}"

def fmt_ts(dt: datetime, multi_day: bool) -> str:
    return f"{dt:%Y-%m-%d %H:%M:%S}" if multi_day else f"{dt:%H:%M:%S}"

def process_log(filepath: str, bucket_min: int, gap_min: int) -> str:
    if not os.path.isfile(filepath):
        fail_file(f"файл не найден: {filepath}")
    size_bytes = os.path.getsize(filepath)
    base_name = os.path.basename(filepath)

    total_lines = 0
    valid_count = 0
    broken_count = 0
    broken_samples: list[tuple[int, str]] = []
    type_counts: dict[str, int] = {}
    bucket_counts: dict[datetime, int] = {}

    min_dt: datetime | None = None
    max_dt: datetime | None = None
    out_of_order = 0

    gaps: list[tuple[datetime, datetime, int]] = []
    err_series: list[tuple[datetime, datetime, int, list[str]]] = []
    cur_err_start: datetime | None = None
    cur_err_end: datetime | None = None
    cur_err_cnt = 0
    cur_err_codes: list[str] = []

    def flush_errors() -> None:
        nonlocal cur_err_start, cur_err_end, cur_err_cnt, cur_err_codes
        if cur_err_cnt >= 3 and cur_err_start is not None and cur_err_end is not None:
            err_series.append((cur_err_start, cur_err_end, cur_err_cnt, cur_err_codes))
        cur_err_start = None
        cur_err_end = None
        cur_err_cnt = 0
        cur_err_codes = []

    with open(filepath, "rb") as fb:
        for line_no, raw_b in enumerate(fb, start=1):
            if line_no == 1 and raw_b.startswith(b"\xef\xbb\xbf"):
                raw_b = raw_b[3:]
            raw_line = raw_b.rstrip(b"\r\n")
            try:
                text = raw_line.decode("utf-8")
            except UnicodeDecodeError:
                total_lines += 1
                broken_count += 1
                if len(broken_samples) < 10:
                    broken_samples.append((line_no, raw_line.decode("utf-8", errors="replace")))
                continue
            if not text.strip():
                continue
            total_lines += 1
            if "\x00" in text:
                broken_count += 1
                if len(broken_samples) < 10:
                    broken_samples.append((line_no, text))
                continue

            cleaned = text.rstrip(" \t")
            m = LINE_RE.match(cleaned)
            if not m:
                broken_count += 1
                if len(broken_samples) < 10:
                    broken_samples.append((line_no, text))
                continue

            dt = parse_stamp(m.group(1))
            if dt is None:
                broken_count += 1
                if len(broken_samples) < 10:
                    broken_samples.append((line_no, text))
                continue

            ev_type = m.group(3).upper()
            desc = m.group(4) or ""
            valid_count += 1
            type_counts[ev_type] = type_counts.get(ev_type, 0) + 1

            b_start = floor_bucket(dt, bucket_min)
            bucket_counts[b_start] = bucket_counts.get(b_start, 0) + 1

            if min_dt is None or dt < min_dt:
                min_dt = dt

            if max_dt is not None:
                if dt < max_dt:
                    out_of_order += 1
                else:
                    delta = dt - max_dt
                    if delta > timedelta(minutes=gap_min):
                        diff_min = int(delta.total_seconds()) // 60
                        gaps.append((max_dt, dt, diff_min))
                    max_dt = dt
            else:
                max_dt = dt

            if ev_type == "ERROR":
                if cur_err_cnt == 0:
                    cur_err_start = dt
                cur_err_end = dt
                cur_err_cnt += 1
                cm = CODE_RE.search(desc)
                if cm:
                    c_val = cm.group(1)
                    if c_val not in cur_err_codes:
                        cur_err_codes.append(c_val)
            else:
                flush_errors()

    flush_errors()

    lines = [
        f"Отчёт по файлу {base_name}:",
        f"  Размер файла: {fmt_size(size_bytes)}",
        f"  Всего строк: {fmt_int(total_lines)}",
        f"  Успешно разобрано: {fmt_int(valid_count)}",
        f"  Битых строк: {fmt_int(broken_count)}" + (" (пропущены)" if broken_count > 0 else ""),
    ]
    if out_of_order > 0:
        lines.append(f"  Записано не по порядку времени: {fmt_int(out_of_order)}")

    if broken_samples:
        lines.append("")
        lines.append("Примеры битых строк:")
        for ln, txt in broken_samples:
            lines.append(f"  строка {ln}: {txt}")

    lines.append("")
    lines.append("Статистика по типам событий:")
    if valid_count == 0:
        lines.append("  нет событий")
    else:
        max_name = max(len(k) for k in type_counts)
        max_cnt_w = max(len(fmt_int(v)) for v in type_counts.values())
        for k, v in type_counts.items():
            pct = v / valid_count * 100.0
            lines.append(f"  {k:<{max_name}}  : {fmt_int(v):>{max_cnt_w}} ({pct:.1f}%)")

    lines.append("")
    lines.append("Пики активности:")
    if valid_count == 0 or min_dt is None or max_dt is None:
        lines.append("  нет данных")
    else:
        multi_day = min_dt.date() != max_dt.date()
        first_b = floor_bucket(min_dt, bucket_min)
        last_b = floor_bucket(max_dt, bucket_min)
        cur_b = first_b
        step = timedelta(minutes=bucket_min)
        best_b = first_b
        best_c = -1
        worst_b = first_b
        worst_c = 10 ** 18
        num_buckets = 0
        while cur_b <= last_b:
            c = bucket_counts.get(cur_b, 0)
            if c > best_c:
                best_c = c
                best_b = cur_b
            if c < worst_c:
                worst_c = c
                worst_b = cur_b
            num_buckets += 1
            cur_b += step
        avg_b = valid_count / num_buckets if num_buckets > 0 else 0.0
        lines.append(f"  Максимальная нагрузка: {fmt_bucket_range(best_b, bucket_min, multi_day)} ({fmt_int(best_c)} {word_events(best_c)})")
        lines.append(f"  Минимальная нагрузка: {fmt_bucket_range(worst_b, bucket_min, multi_day)} ({fmt_int(worst_c)} {word_events(worst_c)})")
        lines.append(f"  Среднее за {bucket_min} мин: {avg_b:.1f}")

    multi_day = (min_dt is not None and max_dt is not None and min_dt.date() != max_dt.date())
    lines.append("")
    lines.append(f"Подозрительные промежутки (более {gap_min} мин без событий):")
    if not gaps:
        lines.append("  не обнаружено")
    else:
        for g1, g2, mins in gaps:
            lines.append(f"  {fmt_ts(g1, multi_day)} – {fmt_ts(g2, multi_day)} ({fmt_int(mins)} мин)")

    lines.append("")
    lines.append("Серии ошибок:")
    if not err_series:
        lines.append("  не обнаружено")
    else:
        for e1, e2, cnt, codes in err_series:
            code_part = f" (code={', '.join(sorted(codes))})" if codes else ""
            lines.append(f"  {fmt_ts(e1, multi_day)}–{fmt_ts(e2, multi_day)}: {fmt_int(cnt)} {word_errors(cnt)} подряд{code_part} - ВОЗМОЖНЫЙ СБОЙ")

    return "\n".join(lines)

def main() -> None:
    filepath, bucket, gap = parse_cli(sys.argv[1:])
    print(process_log(filepath, bucket, gap))

if __name__ == "__main__":
    main()
