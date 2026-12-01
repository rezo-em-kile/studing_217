"""
Система бронирования мест в кинозале (задача 3).

Запуск: python cinema.py ЗАЛ.txt
Файл зала (UTF-8): по строке на ряд, символ на место:
    o - обычное (300 руб.), V - VIP (600 руб.), D - для маломобильных (300 руб.), . - проход.
Команды читаются из стандартного ввода по одной в строке:
    time, session, book, pay, cancel, show, free, history.
"""
import re
import sys
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

# Цена места по символу из файла зала
PRICES = {"o": 300, "V": 600, "D": 300}
# Через сколько минут неоплаченная бронь истекает
HOLD_MINUTES = 10

SEAT_RE = re.compile(r"^([0-9]+):([0-9]+)$")      # РЯД:МЕСТО
NUMBER_RE = re.compile(r"^[0-9]+$")                # номер брони
TIME_RE = re.compile(r"^([0-9]{2}):([0-9]{2})$")   # ЧЧ:ММ

ACTIVE, PAID, CANCELLED, EXPIRED = "active", "paid", "cancelled", "expired"


class CommandError(Exception):
    """Ошибка в команде: печатается как «ОШИБКА: ...», работа продолжается."""


@dataclass
class Booking:
    """Бронь одного места."""
    number: int
    name: str
    session: str
    row: int
    seat: int
    created: int                 # время создания, минуты от 00:00
    status: str = ACTIVE         # active / paid / cancelled
    cancelled_at: int = 0        # время отмены (для истории)


@dataclass
class Session:
    """Сеанс: необязательное время начала и список броней."""
    start: Optional[int]
    bookings: List[Booking] = field(default_factory=list)


def fail(text: str, code: int = 1) -> None:
    """Ошибка запуска или файла зала: сообщение в stderr и выход."""
    sys.stderr.buffer.write(("Ошибка: " + text + "\n").encode("utf-8"))
    sys.exit(code)


def emit(lines: List[str]) -> None:
    """Печатает строки ответа в UTF-8."""
    sys.stdout.buffer.write("".join(line + "\n" for line in lines).encode("utf-8"))
    sys.stdout.buffer.flush()


def parse_time(text: str) -> int:
    """«ЧЧ:ММ» -> минуты от начала суток."""
    match = TIME_RE.match(text)
    if match is None:
        raise CommandError(f"некорректное время «{text}», нужен формат ЧЧ:ММ")
    hours, minutes = int(match.group(1)), int(match.group(2))
    if hours > 23 or minutes > 59:
        raise CommandError(f"некорректное время «{text}», часы 00-23, минуты 00-59")
    return hours * 60 + minutes


def format_time(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def load_hall(path: str) -> List[str]:
    """Читает файл зала. Каждый ряд - строка из символов o, V, D и «.»."""
    try:
        with open(path, "rb") as file:
            data = file.read()
    except OSError as error:
        fail(f"не удалось открыть файл «{path}»: {error.strerror}")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        fail("файл зала должен быть в кодировке UTF-8")

    hall = []
    for line in text.split("\n"):
        line = line.strip()
        if line == "":
            continue
        for seat_number, symbol in enumerate(line, 1):
            if symbol not in "oVD.":
                fail(f"файл зала: ряд {len(hall) + 1}, место {seat_number}: недопустимый символ «{symbol}»")
        hall.append(line)
    if sum(len(row) - row.count(".") for row in hall) == 0:
        fail("в файле зала нет ни одного места")
    return hall


class Cinema:
    """Состояние кинотеатра: зал, часы программы, сеансы и брони. Команды - методы cmd_*."""

    def __init__(self, hall: List[str]) -> None:
        self.hall = hall
        self.total_seats = sum(len(row) - row.count(".") for row in hall)
        self.now = 0                                     # часы программы, минуты от 00:00
        self.sessions: Dict[str, Session] = {}
        self.bookings: Dict[int, Booking] = {}           # номер брони -> бронь
        self.last_number = 0

    # ----- вспомогательное -----
    def find_session(self, name: str) -> Session:
        if name not in self.sessions:
            raise CommandError(f"сеанса «{name}» нет")
        return self.sessions[name]

    def booking_state(self, booking: Booking) -> str:
        """active, paid, cancelled или expired (неоплаченная бронь через 10 минут)."""
        if booking.status == ACTIVE and self.now >= booking.created + HOLD_MINUTES:
            return EXPIRED
        return booking.status

    def occupied_seats(self, session: Session) -> Set[Tuple[int, int]]:
        """Занятые места сеанса: оплаченные и ещё не истёкшие активные брони."""
        return {(b.row, b.seat) for b in session.bookings if self.booking_state(b) in (ACTIVE, PAID)}

    def seat_exists(self, row: int, seat: int) -> bool:
        return 1 <= row <= len(self.hall) and 1 <= seat <= len(self.hall[row - 1]) and self.hall[row - 1][seat - 1] != "."

    def find_booking(self, command: str, line: str) -> Tuple[Booking, int]:
        """Разбирает «pay/cancel НОМЕР ИМЯ» и возвращает бронь, проверив владельца."""
        parts = line.split(None, 2)
        if len(parts) < 3 or NUMBER_RE.match(parts[1]) is None:
            raise CommandError(f"ожидается: {command} НОМЕР ИМЯ")
        number = int(parts[1])
        if number not in self.bookings:
            raise CommandError(f"брони {number} нет")
        booking = self.bookings[number]
        if booking.name != parts[2]:
            raise CommandError(f"бронь {number} оформлена на другого пользователя")
        return booking, number

    def session_arg(self, command: str, line: str) -> Session:
        """Разбирает «show/free/history СЕАНС»."""
        parts = line.split()
        if len(parts) != 2:
            raise CommandError(f"ожидается: {command} СЕАНС")
        return self.find_session(parts[1])

    # ----- команды: каждая возвращает список строк ответа -----
    def cmd_time(self, line: str) -> List[str]:
        parts = line.split()
        if len(parts) != 2:
            raise CommandError("ожидается: time ЧЧ:ММ")
        new_time = parse_time(parts[1])
        if new_time < self.now:
            raise CommandError(f"время нельзя вернуть назад (сейчас {format_time(self.now)})")
        self.now = new_time
        return [f"Время: {format_time(self.now)}"]

    def cmd_session(self, line: str) -> List[str]:
        parts = line.split()
        if len(parts) < 2 or len(parts) > 3:
            raise CommandError("ожидается: session ИМЯ [ЧЧ:ММ]")
        name = parts[1]
        start = parse_time(parts[2]) if len(parts) == 3 else None
        if name in self.sessions:
            raise CommandError(f"сеанс {name} уже существует")
        self.sessions[name] = Session(start=start)
        if start is None:
            return [f"Сеанс {name} добавлен"]
        return [f"Сеанс {name} добавлен (начало в {format_time(start)})"]

    def cmd_book(self, line: str) -> List[str]:
        parts = line.split(None, 3)
        if len(parts) < 3:
            raise CommandError("ожидается: book СЕАНС РЯД:МЕСТО[,РЯД:МЕСТО...] ИМЯ")
        session_name = parts[1]
        session = self.find_session(session_name)
        if len(parts) < 4:
            raise CommandError("не указано имя пользователя")
        user = parts[3]
        if session.start is not None and self.now >= session.start:
            raise CommandError(f"сеанс {session_name} уже начался в {format_time(session.start)}")

        seats = []
        for chunk in parts[2].split(","):
            match = SEAT_RE.match(chunk)
            if match is None:
                raise CommandError(f"неверное место «{chunk}», нужен формат РЯД:МЕСТО")
            seats.append((int(match.group(1)), int(match.group(2))))

        # групповая бронь - всё или ничего: сначала проверяем все места
        taken = self.occupied_seats(session)
        seen = set()
        for row, seat in seats:
            if not self.seat_exists(row, seat):
                raise CommandError(f"ряд {row}, место {seat} не существует")
            if (row, seat) in seen:
                raise CommandError(f"ряд {row}, место {seat} указано дважды")
            seen.add((row, seat))
            if (row, seat) in taken:
                raise CommandError(f"ряд {row}, место {seat} уже забронировано")

        reply = []
        for row, seat in seats:
            self.last_number += 1
            booking = Booking(number=self.last_number, name=user, session=session_name,
                              row=row, seat=seat, created=self.now)
            session.bookings.append(booking)
            self.bookings[booking.number] = booking
            price = PRICES[self.hall[row - 1][seat - 1]]
            reply.append(f"Бронь {booking.number}: {user}, сеанс {session_name}, ряд {row}, место {seat}, {price} руб. - УСПЕШНО")
        return reply

    def cmd_pay(self, line: str) -> List[str]:
        booking, number = self.find_booking("pay", line)
        state = self.booking_state(booking)
        if state == EXPIRED:
            raise CommandError(f"бронь {number} истекла, оплатить нельзя")
        if state == CANCELLED:
            raise CommandError(f"бронь {number} отменена, оплатить нельзя")
        if state == PAID:
            raise CommandError(f"бронь {number} уже оплачена")
        booking.status = PAID
        return [f"Бронь {number} оплачена"]

    def cmd_cancel(self, line: str) -> List[str]:
        booking, number = self.find_booking("cancel", line)
        state = self.booking_state(booking)
        if state == EXPIRED:
            raise CommandError(f"бронь {number} уже истекла")
        if state == CANCELLED:
            raise CommandError(f"бронь {number} уже отменена")
        booking.status = CANCELLED
        booking.cancelled_at = self.now
        return [f"Бронь {number} отменена"]

    def cmd_free(self, line: str) -> List[str]:
        session = self.session_arg("free", line)
        free = self.total_seats - len(self.occupied_seats(session))
        return [f"Свободно мест: {free} из {self.total_seats}"]

    def cmd_show(self, line: str) -> List[str]:
        session = self.session_arg("show", line)
        taken = self.occupied_seats(session)
        width = max(len(row) for row in self.hall)
        label_width = len(f"Ряд {len(self.hall)}: ")
        reply = [(" " * label_width + "".join(str(i).ljust(3) for i in range(1, width + 1))).rstrip()]
        for row_number, row in enumerate(self.hall, 1):
            text = f"Ряд {row_number}: ".ljust(label_width)
            for seat_number, symbol in enumerate(row, 1):
                if symbol == ".":
                    symbol = " "
                elif (row_number, seat_number) in taken:
                    symbol = "x"
                text += symbol.ljust(3)
            reply.append(text.rstrip())
        return reply

    def cmd_history(self, line: str) -> List[str]:
        session = self.session_arg("history", line)
        if not session.bookings:
            return ["История пуста"]
        reply = []
        for booking in session.bookings:
            state = self.booking_state(booking)
            if state == ACTIVE:
                caption = "активно"
            elif state == PAID:
                caption = "оплачено"
            elif state == CANCELLED:
                caption = f"отменено в {format_time(booking.cancelled_at)}"
            else:
                caption = f"истекло в {format_time(booking.created + HOLD_MINUTES)}"
            reply.append(f"  {format_time(booking.created)} {booking.name} → ряд {booking.row}, место {booking.seat} ({caption})")
        return reply

    def execute(self, line: str) -> List[str]:
        """Выполняет одну команду и возвращает строки ответа; при ошибке бросает CommandError."""
        handlers = {
            "time": self.cmd_time, "session": self.cmd_session, "book": self.cmd_book,
            "pay": self.cmd_pay, "cancel": self.cmd_cancel, "show": self.cmd_show,
            "free": self.cmd_free, "history": self.cmd_history,
        }
        command = line.split(None, 1)[0]
        if command not in handlers:
            raise CommandError(f"неизвестная команда «{command}»")
        return handlers[command](line)


def main() -> None:
    if len(sys.argv) != 2:
        fail("укажите ровно один аргумент - файл зала: python cinema.py ЗАЛ.txt", 2)
    cinema = Cinema(load_hall(sys.argv[1]))
    for raw in sys.stdin.buffer:
        line = raw.decode("utf-8", errors="replace").strip()
        if line == "":
            continue
        try:
            reply = cinema.execute(line)
        except CommandError as error:
            reply = [f"ОШИБКА: {error}"]
        emit(reply)


if __name__ == "__main__":
    main()
