import re
import sys
from dataclasses import dataclass, field
from typing import Optional

SEAT_PRICES = {"o": 300, "V": 600, "D": 300}
CLOCK_RE = re.compile(r"^(\d{2}):(\d{2})$")
COORD_RE = re.compile(r"^(\d+):(\d+)$")


def _parse_hhmm(token: str) -> int:
    match = CLOCK_RE.match(token)
    if not match:
        raise ValueError(f"неверный формат времени '{token}'")
    hours = int(match.group(1))
    minutes = int(match.group(2))
    if hours > 23 or minutes > 59:
        raise ValueError(f"время '{token}' вне диапазона 00:00–23:59")
    return hours * 60 + minutes


def _format_hhmm(total_minutes: int) -> str:
    wrapped = total_minutes % (24 * 60)
    return f"{wrapped // 60:02d}:{wrapped % 60:02d}"


class HallLayout:
    def __init__(self, rows: list[str]) -> None:
        self.rows = rows
        self.max_cols = max((len(r) for r in rows), default=0)
        self.total_seats = sum(
            1 for r in rows for ch in r if ch in SEAT_PRICES
        )

    @classmethod
    def from_file(cls, path: str) -> "HallLayout":
        try:
            with open(path, "r", encoding="utf-8") as fh:
                raw_lines = fh.readlines()
        except OSError as err:
            print(f"Ошибка: не удалось открыть файл зала '{path}': {err}", file=sys.stderr)
            sys.exit(1)

        cleaned_rows: list[str] = []
        for idx, raw in enumerate(raw_lines, start=1):
            if idx == 1 and raw.startswith("\ufeff"):
                raw = raw[1:]
            stripped = raw.strip()
            if not stripped:
                continue
            for ch in stripped:
                if ch not in SEAT_PRICES and ch != ".":
                    print(
                        f"Ошибка: недопустимый символ '{ch}' в схеме зала (ряд {len(cleaned_rows) + 1})",
                        file=sys.stderr,
                    )
                    sys.exit(1)
            cleaned_rows.append(stripped)

        if not cleaned_rows:
            print("Ошибка: файл схемы зала пуст", file=sys.stderr)
            sys.exit(1)

        layout = cls(cleaned_rows)
        if layout.total_seats == 0:
            print("Ошибка: в схеме зала нет ни одного посадочного места", file=sys.stderr)
            sys.exit(1)

        return layout

    def seat_price(self, row: int, seat: int) -> Optional[int]:
        if row < 1 or row > len(self.rows):
            return None
        row_str = self.rows[row - 1]
        if seat < 1 or seat > len(row_str):
            return None
        cell = row_str[seat - 1]
        return SEAT_PRICES.get(cell)

    def render_map(self, occupied: set[tuple[int, int]]) -> list[str]:
        label_width = len(f"Ряд {len(self.rows)}: ")
        header_cells = "".join(f"{col:<3}" for col in range(1, self.max_cols + 1)).rstrip()
        lines = [" " * label_width + header_cells]

        for r_idx, row_str in enumerate(self.rows, start=1):
            prefix = f"Ряд {r_idx}: ".ljust(label_width)
            cells: list[str] = []
            for c_idx, ch in enumerate(row_str, start=1):
                if ch == ".":
                    symbol = " "
                elif (r_idx, c_idx) in occupied:
                    symbol = "x"
                else:
                    symbol = ch
                cells.append(f"{symbol:<3}")
            lines.append(prefix + "".join(cells).rstrip())

        return lines


@dataclass
class ReservationTicket:
    ticket_id: int
    session_name: str
    customer: str
    row: int
    seat: int
    price: int
    booked_at: int
    state: str = "active"
    cancelled_at: Optional[int] = None

    @property
    def expires_at(self) -> int:
        return self.booked_at + 10

    def is_holding_seat(self, now: int) -> bool:
        if self.state == "paid":
            return True
        if self.state == "active" and now < self.expires_at:
            return True
        return False

    def history_entry(self, now: int) -> str:
        if self.state == "paid":
            tag = "(оплачено)"
        elif self.state == "cancelled":
            assert self.cancelled_at is not None
            tag = f"(отменено в {_format_hhmm(self.cancelled_at)})"
        elif now >= self.expires_at:
            tag = f"(истекло в {_format_hhmm(self.expires_at)})"
        else:
            tag = "(активно)"

        return f"  {_format_hhmm(self.booked_at)} {self.customer} \u2192 ряд {self.row}, место {self.seat} {tag}"


@dataclass
class ScreeningRoom:
    name: str
    start_time: Optional[int]
    tickets: list[ReservationTicket] = field(default_factory=list)

    def active_occupied_coords(self, now: int) -> set[tuple[int, int]]:
        return {
            (t.row, t.seat)
            for t in self.tickets
            if t.is_holding_seat(now)
        }


class BoxOfficeController:
    def __init__(self, layout: HallLayout) -> None:
        self._layout = layout
        self._clock = 0
        self._sessions: dict[str, ScreeningRoom] = {}
        self._tickets: dict[int, ReservationTicket] = {}
        self._next_ticket_id = 1

    def _cmd_time(self, raw_args: str) -> list[str]:
        tokens = raw_args.split()
        if len(tokens) != 1:
            return ["ОШИБКА: команда time требует ровно один аргумент ЧЧ:ММ"]
        try:
            new_clock = _parse_hhmm(tokens[0])
        except ValueError as err:
            return [f"ОШИБКА: {err}"]
        if new_clock < self._clock:
            return ["ОШИБКА: время не может идти назад"]
        self._clock = new_clock
        return [f"Время: {_format_hhmm(self._clock)}"]

    def _cmd_session(self, raw_args: str) -> list[str]:
        tokens = raw_args.split()
        if len(tokens) not in (1, 2):
            return ["ОШИБКА: неверный формат команды session"]
        name = tokens[0]
        if name in self._sessions:
            return [f"ОШИБКА: сеанс '{name}' уже существует"]

        start_min: Optional[int] = None
        if len(tokens) == 2:
            try:
                start_min = _parse_hhmm(tokens[1])
            except ValueError as err:
                return [f"ОШИБКА: {err}"]

        self._sessions[name] = ScreeningRoom(name=name, start_time=start_min)
        if start_min is None:
            return [f"Сеанс {name} добавлен"]
        return [f"Сеанс {name} добавлен (начало в {_format_hhmm(start_min)})"]

    def _cmd_book(self, raw_args: str) -> list[str]:
        parts = raw_args.split(None, 2)
        if len(parts) < 3:
            return ["ОШИБКА: недостаточно параметров для команды book"]

        session_name, coords_spec, customer_raw = parts
        customer = customer_raw.strip()
        if not customer:
            return ["ОШИБКА: не указано имя пользователя"]

        room = self._sessions.get(session_name)
        if room is None:
            return [f"ОШИБКА: сеанс '{session_name}' не найден"]

        if room.start_time is not None and self._clock >= room.start_time:
            return [f"ОШИБКА: бронирование на сеанс '{session_name}' закрыто"]

        raw_pairs = coords_spec.split(",")
        parsed_targets: list[tuple[int, int, int]] = []
        seen_coords: set[tuple[int, int]] = set()
        occupied_now = room.active_occupied_coords(self._clock)

        for item in raw_pairs:
            match = COORD_RE.match(item)
            if not match:
                return [f"ОШИБКА: неверный формат места '{item}'"]
            r_num = int(match.group(1))
            s_num = int(match.group(2))
            coord = (r_num, s_num)

            if coord in seen_coords:
                return [f"ОШИБКА: место ряд {r_num}, место {s_num} указано дважды"]
            seen_coords.add(coord)

            price = self._layout.seat_price(r_num, s_num)
            if price is None:
                return [f"ОШИБКА: ряд {r_num}, место {s_num} не существует"]

            if coord in occupied_now:
                return [f"ОШИБКА: ряд {r_num}, место {s_num} уже забронировано"]

            parsed_targets.append((r_num, s_num, price))

        responses: list[str] = []
        for r_num, s_num, price in parsed_targets:
            t_id = self._next_ticket_id
            self._next_ticket_id += 1
            ticket = ReservationTicket(
                ticket_id=t_id,
                session_name=session_name,
                customer=customer,
                row=r_num,
                seat=s_num,
                price=price,
                booked_at=self._clock,
            )
            self._tickets[t_id] = ticket
            room.tickets.append(ticket)
            responses.append(
                f"Бронь {t_id}: {customer}, сеанс {session_name}, ряд {r_num}, место {s_num}, {price} руб. - УСПЕШНО"
            )

        return responses

    def _lookup_ticket(self, raw_args: str, action: str) -> tuple[Optional[ReservationTicket], Optional[str]]:
        parts = raw_args.split(None, 1)
        if len(parts) < 2:
            return None, f"ОШИБКА: команда {action} требует номер брони и имя"
        id_token, customer_raw = parts
        customer = customer_raw.strip()
        if not id_token.isdigit() or not customer:
            return None, f"ОШИБКА: некорректные параметры команды {action}"

        ticket = self._tickets.get(int(id_token))
        if ticket is None:
            return None, f"ОШИБКА: бронь {id_token} не найдена"
        if ticket.customer != customer:
            return None, f"ОШИБКА: бронь {id_token} оформлена на другого пользователя"
        return ticket, None

    def _cmd_pay(self, raw_args: str) -> list[str]:
        ticket, err = self._lookup_ticket(raw_args, "pay")
        if err is not None or ticket is None:
            return [err or "ОШИБКА: неверная команда pay"]

        if ticket.state == "paid":
            return [f"ОШИБКА: бронь {ticket.ticket_id} уже оплачена"]
        if ticket.state == "cancelled":
            return [f"ОШИБКА: бронь {ticket.ticket_id} уже отменена"]
        if self._clock >= ticket.expires_at:
            return [f"ОШИБКА: срок оплаты брони {ticket.ticket_id} истёк"]

        ticket.state = "paid"
        return [f"Бронь {ticket.ticket_id} оплачена"]

    def _cmd_cancel(self, raw_args: str) -> list[str]:
        ticket, err = self._lookup_ticket(raw_args, "cancel")
        if err is not None or ticket is None:
            return [err or "ОШИБКА: неверная команда cancel"]

        if ticket.state == "cancelled":
            return [f"ОШИБКА: бронь {ticket.ticket_id} уже отменена"]
        if ticket.state == "active" and self._clock >= ticket.expires_at:
            return [f"ОШИБКА: бронь {ticket.ticket_id} уже истекла"]

        ticket.state = "cancelled"
        ticket.cancelled_at = self._clock
        return [f"Бронь {ticket.ticket_id} отменена"]

    def _get_single_session(self, raw_args: str, cmd_name: str) -> tuple[Optional[ScreeningRoom], Optional[str]]:
        tokens = raw_args.split()
        if len(tokens) != 1:
            return None, f"ОШИБКА: команда {cmd_name} требует одно название сеанса"
        room = self._sessions.get(tokens[0])
        if room is None:
            return None, f"ОШИБКА: сеанс '{tokens[0]}' не найден"
        return room, None

    def _cmd_show(self, raw_args: str) -> list[str]:
        room, err = self._get_single_session(raw_args, "show")
        if err is not None or room is None:
            return [err or "ОШИБКА: неверная команда show"]
        occupied = room.active_occupied_coords(self._clock)
        return self._layout.render_map(occupied)

    def _cmd_free(self, raw_args: str) -> list[str]:
        room, err = self._get_single_session(raw_args, "free")
        if err is not None or room is None:
            return [err or "ОШИБКА: неверная команда free"]
        busy_count = len(room.active_occupied_coords(self._clock))
        free_count = self._layout.total_seats - busy_count
        return [f"Свободно мест: {free_count} из {self._layout.total_seats}"]

    def _cmd_history(self, raw_args: str) -> list[str]:
        room, err = self._get_single_session(raw_args, "history")
        if err is not None or room is None:
            return [err or "ОШИБКА: неверная команда history"]
        if not room.tickets:
            return ["История пуста"]
        return [t.history_entry(self._clock) for t in room.tickets]

    def process_line(self, line: str) -> list[str]:
        stripped = line.strip()
        if not stripped:
            return []

        parts = stripped.split(None, 1)
        cmd = parts[0]
        rest = parts[1] if len(parts) > 1 else ""

        handlers = {
            "time": self._cmd_time,
            "session": self._cmd_session,
            "book": self._cmd_book,
            "pay": self._cmd_pay,
            "cancel": self._cmd_cancel,
            "show": self._cmd_show,
            "free": self._cmd_free,
            "history": self._cmd_history,
        }
        handler = handlers.get(cmd)
        if handler is None:
            return [f"ОШИБКА: неизвестная команда '{cmd}'"]
        return handler(rest)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("Ошибка: укажите ровно один аргумент — файл схемы зала", file=sys.stderr)
        return 2

    layout = HallLayout.from_file(args[0])
    controller = BoxOfficeController(layout)

    for line_no, raw_line in enumerate(sys.stdin, start=1):
        if line_no == 1 and raw_line.startswith("\ufeff"):
            raw_line = raw_line[1:]
        if not raw_line.strip():
            continue
        for out_line in controller.process_line(raw_line):
            print(out_line)

    return 0


if __name__ == "__main__":
    sys.exit(main())