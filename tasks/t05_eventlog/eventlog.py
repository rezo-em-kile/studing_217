import argparse
import os
import re
import sys
from datetime import datetime, timedelta, timezone

TYPE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
TS_PREFIX_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}"
    r"(?:Z|[+-]\d{2}:?\d{2})?)(.*)$"
)
TS_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2}):(\d{2})"
    r"(?:(Z)|([+-])(\d{2}):?(\d{2}))?$"
)
KV_RE = re.compile(r'(?:^|,)\s*([A-Za-z0-9_]+)\s*=\s*("([^"]*)"|([^,]*))')


class CliArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        sys.stderr.write(f"Ошибка: {message}\n")
        sys.exit(2)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = CliArgumentParser(add_help=False)
    parser.add_argument("filepath", nargs="?")
    parser.add_argument("--bucket", default="60")
    parser.add_argument("--gap", default="30")
    parser.add_argument("-h", "--help", action="store_true")
    args = parser.parse_args(argv)

    if args.help or not args.filepath:
        sys.stderr.write("Ошибка: не указан путь к файлу журнала.\n")
        sys.exit(2)

    try:
        bucket = int(args.bucket)
    except ValueError:
        sys.stderr.write("Ошибка: параметр --bucket должен быть целым числом.\n")
        sys.exit(2)

    if bucket <= 0 or 1440 % bucket != 0:
        sys.stderr.write(
            "Ошибка: --bucket должен быть положительным делителем 1440.\n"
        )
        sys.exit(2)

    try:
        gap = int(args.gap)
    except ValueError:
        sys.stderr.write("Ошибка: параметр --gap должен быть целым числом.\n")
        sys.exit(2)

    if gap < 0:
        sys.stderr.write("Ошибка: параметр --gap не может быть отрицательным.\n")
        sys.exit(2)

    args.bucket = bucket
    args.gap = gap
    return args


def parse_timestamp_utc(raw_ts: str) -> datetime | None:
    match = TS_RE.match(raw_ts.strip())
    if not match:
        return None
    (
        year_s,
        month_s,
        day_s,
        hour_s,
        minute_s,
        second_s,
        z_flag,
        sign,
        tz_h_s,
        tz_m_s,
    ) = match.groups()
    try:
        dt = datetime(
            int(year_s),
            int(month_s),
            int(day_s),
            int(hour_s),
            int(minute_s),
            int(second_s),
        )
    except ValueError:
        return None

    if z_flag:
        return dt.replace(tzinfo=timezone.utc)
    if sign:
        tz_h = int(tz_h_s)
        tz_m = int(tz_m_s)
        if tz_h > 14 or tz_m > 59:
            return None
        delta = timedelta(hours=tz_h, minutes=tz_m)
        if sign == "-":
            delta = -delta
        tz = timezone(delta)
        return dt.replace(tzinfo=tz).astimezone(timezone.utc)
    return dt.replace(tzinfo=timezone.utc)


def extract_codes(description: str) -> list[str]:
    codes: list[str] = []
    if not description:
        return codes
    for match in KV_RE.finditer(description):
        key, _, quoted_val, plain_val = match.groups()
        if key == "code":
            val = (
                quoted_val
                if quoted_val is not None
                else (plain_val.strip() if plain_val is not None else "")
            )
            if val:
                codes.append(val)
    return codes


def parse_line(raw_line: str) -> tuple[datetime, str, list[str]] | None:
    line = raw_line.strip()
    if not line:
        return None

    prefix_match = TS_PREFIX_RE.match(line)
    if not prefix_match:
        return None

    raw_ts, rest = prefix_match.groups()
    dt_utc = parse_timestamp_utc(raw_ts)
    if dt_utc is None:
        return None

    rest_no_spaces = rest.lstrip(" ")
    if not rest_no_spaces:
        return None

    rest_trimmed = rest.lstrip(" \t")
    if not rest_trimmed:
        return None

    first_non_ws = next(iter(rest_trimmed))
    if first_non_ws in ("|", ";"):
        sep = first_non_ws
        other = ";" if sep == "|" else "|"
        if other in rest_trimmed:
            return None
        after_sep = rest_trimmed[1:]
        parts = after_sep.split(sep, 1)
        iter_parts = iter(parts)
        raw_type = next(iter_parts).strip()
        raw_desc = next(iter_parts, "").strip()
    elif "\t" in rest_no_spaces and next(iter(rest_no_spaces)) == "\t":
        sep = "\t"
        parts = [p.strip() for p in rest_no_spaces.split("\t") if p.strip()]
        if not parts:
            return None
        iter_parts = iter(parts)
        raw_type = next(iter_parts).strip()
        raw_desc = next(iter_parts, "").strip()
    else:
        return None

    if not TYPE_RE.match(raw_type):
        return None

    event_type = raw_type.upper()
    codes = extract_codes(raw_desc)
    return dt_utc, event_type, codes
def get_bucket_start(dt_utc: datetime, bucket_min: int) -> datetime:
    midnight = dt_utc.replace(hour=0, minute=0, second=0, microsecond=0)
    minutes_from_midnight = (dt_utc.hour * 60) + dt_utc.minute
    bucket_index = minutes_from_midnight // bucket_min
    return midnight + timedelta(minutes=bucket_index * bucket_min)


def finalize_error_streak(
    streak_count: int,
    streak_start: datetime | None,
    streak_end: datetime | None,
    streak_codes: set[str],
    streaks_out: list[tuple[datetime, datetime, int, list[str]]],
) -> None:
    if streak_count >= 3 and streak_start is not None and streak_end is not None:
        streaks_out.append(
            (streak_start, streak_end, streak_count, sorted(streak_codes))
        )


def analyze_stream(filepath: str, bucket_min: int, gap_min: int) -> dict:
    total_non_empty = 0
    valid_count = 0
    broken_count = 0
    broken_examples: list[tuple[int, str]] = []
    out_of_order_count = 0

    type_counts: dict[str, int] = {}
    bucket_counts: dict[datetime, int] = {}

    min_dt: datetime | None = None
    max_dt: datetime | None = None
    gaps: list[tuple[datetime, datetime, int]] = []

    err_count = 0
    err_start: datetime | None = None
    err_end: datetime | None = None
    err_codes: set[str] = set()
    error_streaks: list[tuple[datetime, datetime, int, list[str]]] = []

    with open(filepath, "r", encoding="utf-8-sig", errors="replace") as fh:
        for line_num, raw_line in enumerate(fh, start=1):
            stripped = raw_line.rstrip("\r\n")
            if not stripped.strip():
                continue

            total_non_empty += 1
            parsed = parse_line(stripped)
            if parsed is None:
                broken_count += 1
                if len(broken_examples) < 10:
                    broken_examples.append((line_num, stripped))
                continue

            dt_utc, event_type, codes = parsed
            valid_count += 1
            type_counts[event_type] = type_counts.get(event_type, 0) + 1

            b_start = get_bucket_start(dt_utc, bucket_min)
            bucket_counts[b_start] = bucket_counts.get(b_start, 0) + 1

            if min_dt is None or dt_utc < min_dt:
                min_dt = dt_utc

            if max_dt is None:
                max_dt = dt_utc
            elif dt_utc < max_dt:
                out_of_order_count += 1
            else:
                diff_sec = (dt_utc - max_dt).total_seconds()
                if diff_sec > gap_min * 60:
                    diff_min = int(diff_sec // 60)
                    gaps.append((max_dt, dt_utc, diff_min))
                max_dt = dt_utc

            if event_type == "ERROR":
                if err_count == 0:
                    err_start = dt_utc
                err_end = dt_utc
                err_count += 1
                err_codes.update(codes)
            else:
                finalize_error_streak(
                    err_count, err_start, err_end, err_codes, error_streaks
                )
                err_count = 0
                err_start = None
                err_end = None
                err_codes.clear()

    finalize_error_streak(
        err_count, err_start, err_end, err_codes, error_streaks
    )

    peak_info = None
    if min_dt is not None and max_dt is not None:
        first_bucket = get_bucket_start(min_dt, bucket_min)
        last_bucket = get_bucket_start(max_dt, bucket_min)
        step = timedelta(minutes=bucket_min)

        best_max_bucket = first_bucket
        best_max_val = bucket_counts.get(first_bucket, 0)
        best_min_bucket = first_bucket
        best_min_val = bucket_counts.get(first_bucket, 0)

        curr = first_bucket
        num_buckets = 0
        while curr <= last_bucket:
            val = bucket_counts.get(curr, 0)
            if val > best_max_val:
                best_max_val = val
                best_max_bucket = curr
            if val < best_min_val:
                best_min_val = val
                best_min_bucket = curr
            num_buckets += 1
            curr += step

        avg_val = valid_count / num_buckets if num_buckets > 0 else 0.0
        peak_info = {
            "max_bucket": best_max_bucket,
            "max_val": best_max_val,
            "min_bucket": best_min_bucket,
            "min_val": best_min_val,
            "avg_val": avg_val,
            "bucket_min": bucket_min,
        }

    multi_day = False
    if min_dt is not None and max_dt is not None:
        multi_day = min_dt.date() != max_dt.date()

    return {
        "total_non_empty": total_non_empty,
        "valid_count": valid_count,
        "broken_count": broken_count,
        "broken_examples": broken_examples,
        "out_of_order_count": out_of_order_count,
        "type_counts": type_counts,
        "peak_info": peak_info,
        "gaps": gaps,
        "gap_min": gap_min,
        "error_streaks": error_streaks,
        "multi_day": multi_day,
    }
def format_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} Б"
    kb = num_bytes / 1024
    if kb < 1024:
        return f"{kb:.1f} КБ"
    mb = kb / 1024
    return f"{mb:.1f} МБ"


def format_int(value: int) -> str:
    if value < 1000:
        return str(value)
    return f"{value:,}".replace(",", " ")


def pluralize(n: int, form1: str, form2: str, form5: str) -> str:
    n_abs = abs(n) % 100
    n1 = n_abs % 10
    if 11 <= n_abs <= 19:
        return form5
    if n1 == 1:
        return form1
    if 2 <= n1 <= 4:
        return form2
    return form5


def format_dt(dt_utc: datetime, multi_day: bool) -> str:
    if multi_day:
        return dt_utc.strftime("%Y-%m-%d %H:%M:%S")
    return dt_utc.strftime("%H:%M:%S")


def format_bucket_range(
    b_start: datetime, bucket_min: int, multi_day: bool
) -> str:
    b_end = b_start + timedelta(minutes=bucket_min)
    end_str = b_end.strftime("%H:%M")
    if multi_day:
        start_str = b_start.strftime("%Y-%m-%d %H:%M")
    else:
        start_str = b_start.strftime("%H:%M")
    return f"{start_str}–{end_str}"


def build_report(filename: str, file_size: int, stats: dict) -> str:
    lines: list[str] = []
    multi_day = stats["multi_day"]
    total_non_empty = stats["total_non_empty"]
    valid_count = stats["valid_count"]
    broken_count = stats["broken_count"]
    out_of_order = stats["out_of_order_count"]

    lines.append(f"Отчёт по файлу {filename}:")
    lines.append(f"  Размер файла: {format_size(file_size)}")
    lines.append(f"  Всего строк: {format_int(total_non_empty)}")
    lines.append(f"  Успешно разобрано: {format_int(valid_count)}")
    if broken_count == 0:
        lines.append("  Битых строк: 0")
    else:
        lines.append(
            f"  Битых строк: {format_int(broken_count)} (пропущены)"
        )
    if out_of_order > 0:
        lines.append(
            f"  Записано не по порядку времени: {format_int(out_of_order)}"
        )

    broken_examples = stats["broken_examples"]
    if broken_examples:
        lines.append("")
        lines.append("Примеры битых строк:")
        for line_num, text in broken_examples:
            lines.append(f"  строка {format_int(line_num)}: {text}")

    lines.append("")
    lines.append("Статистика по типам событий:")
    type_counts: dict[str, int] = stats["type_counts"]
    if not type_counts:
        lines.append("  нет событий")
    else:
        max_name_len = max(len(name) for name in type_counts)
        pad_width = max_name_len + 2
        max_cnt_width = max(len(format_int(c)) for c in type_counts.values())
        for ev_type, count in type_counts.items():
            pct = (count / valid_count * 100.0) if valid_count > 0 else 0.0
            cnt_str = format_int(count).rjust(max_cnt_width)
            lines.append(
                f"  {ev_type.ljust(pad_width)}: {cnt_str} ({pct:.1f}%)"
            )

    lines.append("")
    lines.append("Пики активности:")
    peak_info = stats["peak_info"]
    if peak_info is None:
        lines.append("  нет данных")
    else:
        b_min = peak_info["bucket_min"]
        max_range = format_bucket_range(
            peak_info["max_bucket"], b_min, multi_day
        )
        max_v = peak_info["max_val"]
        max_word = pluralize(max_v, "событие", "события", "событий")
        lines.append(
            f"  Максимальная нагрузка: {max_range} "
            f"({format_int(max_v)} {max_word})"
        )

        min_range = format_bucket_range(
            peak_info["min_bucket"], b_min, multi_day
        )
        min_v = peak_info["min_val"]
        min_word = pluralize(min_v, "событие", "события", "событий")
        lines.append(
            f"  Минимальная нагрузка: {min_range} "
            f"({format_int(min_v)} {min_word})"
        )
        lines.append(
            f"  Среднее за {b_min} мин: {peak_info['avg_val']:.1f}"
        )

    lines.append("")
    gap_min = stats["gap_min"]
    lines.append(
        f"Подозрительные промежутки (более {gap_min} мин без событий):"
    )
    gaps = stats["gaps"]
    if not gaps:
        lines.append("  не обнаружено")
    else:
        for start_dt, end_dt, diff_min in gaps:
            s_str = format_dt(start_dt, multi_day)
            e_str = format_dt(end_dt, multi_day)
            lines.append(
                f"  {s_str} – {e_str} ({format_int(diff_min)} мин)"
            )

    lines.append("")
    lines.append("Серии ошибок:")
    streaks = stats["error_streaks"]
    if not streaks:
        lines.append("  не обнаружено")
    else:
        for s_dt, e_dt, cnt, codes in streaks:
            s_str = format_dt(s_dt, multi_day)
            e_str = format_dt(e_dt, multi_day)
            err_word = pluralize(cnt, "ошибка", "ошибки", "ошибок")
            if codes:
                joined_codes = ", ".join(codes)
                code_part = f" (code={joined_codes})"
            else:
                code_part = ""
            lines.append(
                f"  {s_str}–{e_str}: {format_int(cnt)} {err_word} подряд"
                f"{code_part} - ВОЗМОЖНЫЙ СБОЙ"
            )

    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    args = parse_args(argv)

    if not os.path.exists(args.filepath):
        sys.stderr.write(f"Ошибка: файл не найден: {args.filepath}\n")
        return 1
    if os.path.isdir(args.filepath):
        sys.stderr.write(
            f"Ошибка: указанный путь является каталогом: {args.filepath}\n"
        )
        return 1

    try:
        file_size = os.path.getsize(args.filepath)
        stats = analyze_stream(args.filepath, args.bucket, args.gap)
    except OSError as exc:
        sys.stderr.write(f"Ошибка: не удалось прочитать файл: {exc}\n")
        return 1

    filename = os.path.basename(args.filepath)
    report = build_report(filename, file_size, stats)
    print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
