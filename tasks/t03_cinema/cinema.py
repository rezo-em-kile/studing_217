import re
import sys

SEAT_PRICES = {"o": 300, "V": 600, "D": 300}
CLOCK_RE = re.compile(r"^(\d{1,2}):(\d{2})$")
SEAT_COORD_RE = re.compile(r"^(\d+):(\d+)$")

def fatal(msg: str, code: int = 1) -> None:
    print(f"Ошибка: {msg}", file=sys.stderr)
    sys.exit(code)

def parse_clock_mins(raw: str) -> int | None:
    m = CLOCK_RE.match(raw)
    if not m:
        return None
    hh, mm = int(m.group(1)), int(m.group(2))
    if hh > 23 or mm > 59:
        return None
    return hh * 60 + mm

def format_mins(total: int) -> str:
    wrapped = total % 1440
    return f"{wrapped // 60:02d}:{wrapped % 60:02d}"

class Booking:
    __slots__ = (
        "bid", "session_name", "user", "row", "seat", "price",
        "created_at", "expires_at", "status", "status_time"
    )

    def __init__(
        self, bid: int, session_name: str, user: str,
        row: int, seat: int, price: int, created_at: int
    ) -> None:
        self.bid = bid
        self.session_name = session_name
        self.user = user
        self.row = row
        self.seat = seat
        self.price = price
        self.created_at = created_at
        self.expires_at = created_at + 10
        self.status = "active"
        self.status_time = created_at

    def refresh(self, now: int) -> None:
        if self.status == "active" and now >= self.expires_at:
            self.status = "expired"
            self.status_time = self.expires_at

class Session:
    def __init__(self, name: str, start_mins: int | None, layout: list[str]) -> None:
        self.name = name
        self.start_mins = start_mins
        self.layout = layout
        self.bookings: list[Booking] = []
        self.active_grid: dict[tuple[int, int], Booking] = {}

    def sync_time(self, now: int) -> None:
        expired_coords = []
        for coord, bk in self.active_grid.items():
            bk.refresh(now)
            if bk.status == "expired":
                expired_coords.append(coord)
        for coord in expired_coords:
            del self.active_grid[coord]

def load_hall(path: str) -> list[str]:
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError as exc:
        fatal(f"не удалось открыть файл зала «{path}»: {exc.strerror or exc}")

    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        fatal("файл зала должен быть в кодировке UTF-8")

    rows: list[str] = []
    for idx, line in enumerate(text.splitlines(), start=1):
        cleaned = line.strip()
        if not cleaned:
            continue
        for ch in cleaned:
            if ch not in ("o", "V", "D", "."):
                fatal(f"ряд {idx}: недопустимый символ места «{ch}»")
        rows.append(cleaned)

    if not rows:
        fatal("файл зала не содержит ни одного ряда")
    if sum(1 for r in rows for c in r if c in SEAT_PRICES) == 0:
        fatal("в зале нет ни одного места")
    return rows

def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    if len(sys.argv) != 2:
        fatal("использование: python cinema.py ЗАЛ.txt", code=2)

    hall_layout = load_hall(sys.argv[1])
    total_bookable = sum(1 for row in hall_layout for ch in row if ch in SEAT_PRICES)

    current_time = 0
    sessions: dict[str, Session] = {}
    all_bookings: dict[int, Booking] = {}
    next_bid = 1

    try:
        stdin_text = sys.stdin.buffer.read().decode("utf-8-sig")
    except UnicodeDecodeError:
        fatal("входной поток должен быть в кодировке UTF-8")

    for line in stdin_text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue

        parts = stripped.split(" ", 1)
        cmd = parts[0]
        rest = parts[1].strip() if len(parts) > 1 else ""

        if cmd == "time":
            tokens = rest.split()
            if len(tokens) != 1:
                print("ОШИБКА: неверный формат команды time")
                continue
            mins = parse_clock_mins(tokens[0])
            if mins is None:
                print(f"ОШИБКА: некорректное время «{tokens[0]}»")
                continue
            if mins < current_time:
                print("ОШИБКА: время не может идти назад")
                continue
            current_time = mins
            for sess in sessions.values():
                sess.sync_time(current_time)
            print(f"Время: {format_mins(current_time)}")

        elif cmd == "session":
            tokens = rest.split()
            if len(tokens) not in (1, 2):
                print("ОШИБКА: неверный формат команды session")
                continue
            s_name = tokens[0]
            if s_name in sessions:
                print(f"ОШИБКА: сеанс {s_name} уже существует")
                continue
            start_m: int | None = None
            if len(tokens) == 2:
                start_m = parse_clock_mins(tokens[1])
                if start_m is None:
                    print(f"ОШИБКА: некорректное время начала «{tokens[1]}»")
                    continue
            sessions[s_name] = Session(s_name, start_m, hall_layout)
            if start_m is None:
                print(f"Сеанс {s_name} добавлен")
            else:
                print(f"Сеанс {s_name} добавлен (начало в {format_mins(start_m)})")

        elif cmd == "book":
            tokens = rest.split(None, 2)
            if len(tokens) < 3 or not tokens[2].strip():
                print("ОШИБКА: неверный формат команды book")
                continue
            s_name, coords_raw, user_name = tokens[0], tokens[1], tokens[2].strip()
            if s_name not in sessions:
                print(f"ОШИБКА: сеанс {s_name} не найден")
                continue
            sess = sessions[s_name]
            sess.sync_time(current_time)
            if sess.start_mins is not None and current_time >= sess.start_mins:
                print(f"ОШИБКА: сеанс {s_name} уже начался, бронирование закрыто")
                continue

            coord_items = coords_raw.split(",")
            parsed_coords: list[tuple[int, int, int]] = []
            seen_coords: set[tuple[int, int]] = set()
            err_msg: str | None = None

            for item in coord_items:
                m = SEAT_COORD_RE.match(item)
                if not m:
                    err_msg = f"некорректные координаты места «{item}»"
                    break
                r_num, s_num = int(m.group(1)), int(m.group(2))
                if r_num < 1 or r_num > len(hall_layout):
                    err_msg = f"ряда {r_num} не существует"
                    break
                row_str = hall_layout[r_num - 1]
                if s_num < 1 or s_num > len(row_str):
                    err_msg = f"места {s_num} в ряду {r_num} не существует"
                    break
                seat_ch = row_str[s_num - 1]
                if seat_ch == ".":
                    err_msg = f"ряд {r_num}, место {s_num} является проходом"
                    break
                if (r_num, s_num) in seen_coords:
                    err_msg = f"ряд {r_num}, место {s_num} указано дважды"
                    break
                if (r_num, s_num) in sess.active_grid:
                    err_msg = f"ряд {r_num}, место {s_num} уже забронировано"
                    break
                seen_coords.add((r_num, s_num))
                parsed_coords.append((r_num, s_num, SEAT_PRICES[seat_ch]))

            if err_msg is not None:
                print(f"ОШИБКА: {err_msg}")
                continue

            for r_num, s_num, price in parsed_coords:
                bk = Booking(next_bid, s_name, user_name, r_num, s_num, price, current_time)
                next_bid += 1
                sess.bookings.append(bk)
                sess.active_grid[(r_num, s_num)] = bk
                all_bookings[bk.bid] = bk
                print(
                    f"Бронь {bk.bid}: {user_name}, сеанс {s_name}, "
                    f"ряд {r_num}, место {s_num}, {price} руб. - УСПЕШНО"
                )
        elif cmd == "pay":
            tokens = rest.split(None, 1)
            if len(tokens) < 2 or not tokens[1].strip():
                print("ОШИБКА: неверный формат команды pay")
                continue
            try:
                bid = int(tokens[0])
            except ValueError:
                print("ОШИБКА: номер брони должен быть числом")
                continue
            user_name = tokens[1].strip()
            if bid not in all_bookings:
                print(f"ОШИБКА: бронь {bid} не найдена")
                continue
            bk = all_bookings[bid]
            sessions[bk.session_name].sync_time(current_time)
            if bk.user != user_name:
                print(f"ОШИБКА: бронь {bid} принадлежит другому пользователю")
                continue
            if bk.status == "paid":
                print(f"ОШИБКА: бронь {bid} уже оплачена")
                continue
            if bk.status == "cancelled":
                print(f"ОШИБКА: бронь {bid} уже отменена")
                continue
            if bk.status == "expired":
                print(f"ОШИБКА: срок действия брони {bid} истёк")
                continue
            bk.status = "paid"
            bk.status_time = current_time
            print(f"Бронь {bid} оплачена")

        elif cmd == "cancel":
            tokens = rest.split(None, 1)
            if len(tokens) < 2 or not tokens[1].strip():
                print("ОШИБКА: неверный формат команды cancel")
                continue
            try:
                bid = int(tokens[0])
            except ValueError:
                print("ОШИБКА: номер брони должен быть числом")
                continue
            user_name = tokens[1].strip()
            if bid not in all_bookings:
                print(f"ОШИБКА: бронь {bid} не найдена")
                continue
            bk = all_bookings[bid]
            sess = sessions[bk.session_name]
            sess.sync_time(current_time)
            if bk.user != user_name:
                print(f"ОШИБКА: бронь {bid} принадлежит другому пользователю")
                continue
            if bk.status == "cancelled":
                print(f"ОШИБКА: бронь {bid} уже отменена")
                continue
            if bk.status == "expired":
                print(f"ОШИБКА: срок действия брони {bid} истёк")
                continue
            bk.status = "cancelled"
            bk.status_time = current_time
            sess.active_grid.pop((bk.row, bk.seat), None)
            print(f"Бронь {bid} отменена")

        elif cmd == "show":
            tokens = rest.split()
            if len(tokens) != 1:
                print("ОШИБКА: неверный формат команды show")
                continue
            s_name = tokens[0]
            if s_name not in sessions:
                print(f"ОШИБКА: сеанс {s_name} не найден")
                continue
            sess = sessions[s_name]
            sess.sync_time(current_time)

            label_width = len(f"Ряд {len(hall_layout)}:")
            max_cols = max(len(r) for r in hall_layout)
            header_cells = "".join(f"{col:<3}" for col in range(1, max_cols + 1)).rstrip()
            print(f"{' ' * (label_width + 1)}{header_cells}")

            for r_idx, row_str in enumerate(hall_layout, start=1):
                lbl = f"Ряд {r_idx}:".ljust(label_width)
                cells = []
                for c_idx, ch in enumerate(row_str, start=1):
                    if ch == ".":
                        disp = " "
                    elif (r_idx, c_idx) in sess.active_grid:
                        disp = "x"
                    else:
                        disp = ch
                    cells.append(f"{disp:<3}")
                print(f"{lbl} {''.join(cells).rstrip()}")

        elif cmd == "free":
            tokens = rest.split()
            if len(tokens) != 1:
                print("ОШИБКА: неверный формат команды free")
                continue
            s_name = tokens[0]
            if s_name not in sessions:
                print(f"ОШИБКА: сеанс {s_name} не найден")
                continue
            sess = sessions[s_name]
            sess.sync_time(current_time)
            free_cnt = total_bookable - len(sess.active_grid)
            print(f"Свободно мест: {free_cnt} из {total_bookable}")

        elif cmd == "history":
            tokens = rest.split()
            if len(tokens) != 1:
                print("ОШИБКА: неверный формат команды history")
                continue
            s_name = tokens[0]
            if s_name not in sessions:
                print(f"ОШИБКА: сеанс {s_name} не найден")
                continue
            sess = sessions[s_name]
            sess.sync_time(current_time)
            if not sess.bookings:
                print("История пуста")
                continue
            for bk in sess.bookings:
                if bk.status == "active":
                    st_text = "(активно)"
                elif bk.status == "paid":
                    st_text = "(оплачено)"
                elif bk.status == "cancelled":
                    st_text = f"(отменено в {format_mins(bk.status_time)})"
                else:
                    st_text = f"(истекло в {format_mins(bk.status_time)})"
                print(
                    f"  {format_mins(bk.created_at)} {bk.user} \u2192 "
                    f"ряд {bk.row}, место {bk.seat} {st_text}"
                )

        else:
            print(f"ОШИБКА: неизвестная команда «{cmd}»")

if __name__ == "__main__":
    main()
