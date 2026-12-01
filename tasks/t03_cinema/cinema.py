import re
import sys
from dataclasses import dataclass, field

# Цена места по символу из файла зала
PRICES = {"o": 300, "V": 600, "D": 300}
# Через сколько минут неоплаченная бронь истекает
HOLD_MINUTES = 10

SEAT_RE = re.compile(r"^([0-9]+):([0-9]+)$")      # РЯД:МЕСТО
NUMBER_RE = re.compile(r"^[0-9]+$")                 # номер брони
TIME_RE = re.compile(r"^([0-9]{2}):([0-9]{2})$")  # ЧЧ:ММ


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
    status: str = "active"       # active / paid / cancelled
    cancelled_at: int = 0        # время отмены (для истории)


@dataclass
class Session:
    """Сеанс: необязательное время начала и список броней."""
    start: object                # минуты от 00:00 или None
    bookings: list = field(default_factory=list)


def fail(text, code=1):
    """Ошибка запуска или файла зала: сообщение в stderr и выход."""
    sys.stderr.buffer.write(("Ошибка: " + text + "\n").encode("utf-8"))
    sys.exit(code)


def emit(lines):
    sys.stdout.buffer.write("".join(line + "\n" for line in lines).encode("utf-8"))
    sys.stdout.buffer.flush()


def parse_time(text):
    """«ЧЧ:ММ» -> минуты от начала суток."""
    match = TIME_RE.match(text)
    if match is None:
        raise CommandError(f"некорректное время «{text}», нужен формат ЧЧ:ММ")
    hours = int(match.group(1))
    minutes = int(match.group(2))
    if hours > 23 or minutes > 59:
        raise CommandError(f"некорректное время «{text}», часы 00-23, минуты 00-59")
    return hours * 60 + minutes


def format_time(m):
    return f"{m // 60:02d}:{m % 60:02d}"


# ---------- запуск и файл зала ----------
if len(sys.argv) != 2:
    fail("укажите ровно один аргумент - файл зала: python cinema.py ЗАЛ.txt", 2)

try:
    with open(sys.argv[1], "rb") as file:
        data = file.read()
except OSError as error:
    fail(f"не удалось открыть файл «{sys.argv[1]}»: {error.strerror}")

try:
    text = data.decode("utf-8-sig")
except UnicodeDecodeError:
    fail("файл зала должен быть в кодировке UTF-8")

hall = []          # ряды зала: строки из символов o, V, D и «.»
for line in text.split("\n"):
    line = line.strip()
    if line == "":
        continue
    for seat_number, symbol in enumerate(line, 1):
        if symbol not in "oVD.":
            fail(f"файл зала: ряд {len(hall) + 1}, место {seat_number}: недопустимый символ «{symbol}»")
    hall.append(line)

TOTAL_SEATS = sum(len(row) - row.count(".") for row in hall)
if TOTAL_SEATS == 0:
    fail("в файле зала нет ни одного места")


# ---------- состояние ----------
now = 0        # часы программы, минуты от 00:00
sessions = {}      # название сеанса -> {"start": минуты или None, "bookings": [...]}
bookings_by_number = {}       # номер брони -> бронь
last_number = 0     # номер последней созданной брони


def find_session(name):
    if name not in sessions:
        raise CommandError(f"сеанса «{name}» нет")
    return sessions[name]


def booking_state(booking):
    """active, paid, cancelled или expired (неоплаченная бронь через 10 минут)."""
    if booking.status == "active" and now >= booking.created + HOLD_MINUTES:
        return "expired"
    return booking.status


def occupied_seats(session):
    """Множество занятых мест сеанса: оплаченные и ещё не истёкшие активные брони."""
    result = set()
    for booking in session.bookings:
        if booking_state(booking) in ("active", "paid"):
            result.add((booking.row, booking.seat))
    return result


# ---------- команды ----------
for raw in sys.stdin.buffer:
    line = raw.decode("utf-8", errors="replace").strip()
    if line == "":
        continue
    command = line.split(None, 1)[0]
    reply = []
    try:
        if command == "time":
            parts = line.split()
            if len(parts) != 2:
                raise CommandError("ожидается: time ЧЧ:ММ")
            new_time = parse_time(parts[1])
            if new_time < now:
                raise CommandError(f"время нельзя вернуть назад (сейчас {format_time(now)})")
            now = new_time
            reply.append(f"Время: {format_time(now)}")

        elif command == "session":
            parts = line.split()
            if len(parts) < 2 or len(parts) > 3:
                raise CommandError("ожидается: session ИМЯ [ЧЧ:ММ]")
            name = parts[1]
            start = None
            if len(parts) == 3:
                start = parse_time(parts[2])
            if name in sessions:
                raise CommandError(f"сеанс {name} уже существует")
            sessions[name] = Session(start=start)
            if start is None:
                reply.append(f"Сеанс {name} добавлен")
            else:
                reply.append(f"Сеанс {name} добавлен (начало в {format_time(start)})")

        elif command == "book":
            parts = line.split(None, 3)
            if len(parts) < 3:
                raise CommandError("ожидается: book СЕАНС РЯД:МЕСТО[,РЯД:МЕСТО...] ИМЯ")
            session_name = parts[1]
            session = find_session(session_name)
            if len(parts) < 4:
                raise CommandError("не указано имя пользователя")
            user = parts[3]
            if session.start is not None and now >= session.start:
                raise CommandError(f"сеанс {session_name} уже начался в {format_time(session.start)}")

            seats = []
            for chunk in parts[2].split(","):
                match = SEAT_RE.match(chunk)
                if match is None:
                    raise CommandError(f"неверное место «{chunk}», нужен формат РЯД:МЕСТО")
                seats.append((int(match.group(1)), int(match.group(2))))

            # групповая бронь - всё или ничего: сначала проверяем все места
            taken = occupied_seats(session)
            seen = set()
            for row, seat in seats:
                if row < 1 or row > len(hall) or seat < 1 or seat > len(hall[row - 1]) or hall[row - 1][seat - 1] == ".":
                    raise CommandError(f"ряд {row}, место {seat} не существует")
                if (row, seat) in seen:
                    raise CommandError(f"ряд {row}, место {seat} указано дважды")
                seen.add((row, seat))
                if (row, seat) in taken:
                    raise CommandError(f"ряд {row}, место {seat} уже забронировано")

            for row, seat in seats:
                last_number = last_number + 1
                booking = Booking(number=last_number, name=user, session=session_name, row=row, seat=seat,
                                  created=now)
                session.bookings.append(booking)
                bookings_by_number[last_number] = booking
                price = PRICES[hall[row - 1][seat - 1]]
                reply.append(f"Бронь {last_number}: {user}, сеанс {session_name}, ряд {row}, место {seat}, {price} руб. - УСПЕШНО")

        elif command == "pay" or command == "cancel":
            parts = line.split(None, 2)
            if len(parts) < 3 or NUMBER_RE.match(parts[1]) is None:
                raise CommandError(f"ожидается: {command} НОМЕР ИМЯ")
            number = int(parts[1])
            if number not in bookings_by_number:
                raise CommandError(f"брони {number} нет")
            booking = bookings_by_number[number]
            if booking.name != parts[2]:
                raise CommandError(f"бронь {number} оформлена на другого пользователя")
            state = booking_state(booking)
            if command == "pay":
                if state == "expired":
                    raise CommandError(f"бронь {number} истекла, оплатить нельзя")
                if state == "cancelled":
                    raise CommandError(f"бронь {number} отменена, оплатить нельзя")
                if state == "paid":
                    raise CommandError(f"бронь {number} уже оплачена")
                booking.status = "paid"
                reply.append(f"Бронь {number} оплачена")
            else:
                if state == "expired":
                    raise CommandError(f"бронь {number} уже истекла")
                if state == "cancelled":
                    raise CommandError(f"бронь {number} уже отменена")
                booking.status = "cancelled"
                booking.cancelled_at = now
                reply.append(f"Бронь {number} отменена")

        elif command == "show" or command == "free" or command == "history":
            parts = line.split()
            if len(parts) != 2:
                raise CommandError(f"ожидается: {command} СЕАНС")
            session = find_session(parts[1])
            taken = occupied_seats(session)

            if command == "free":
                reply.append(f"Свободно мест: {TOTAL_SEATS - len(taken)} из {TOTAL_SEATS}")

            elif command == "show":
                width = max(len(row) for row in hall)
                label_width = len(f"Ряд {len(hall)}: ")
                reply.append((" " * label_width + "".join(str(i).ljust(3) for i in range(1, width + 1))).rstrip())
                for row_number, row in enumerate(hall, 1):
                    text = f"Ряд {row_number}: ".ljust(label_width)
                    for seat_number, symbol in enumerate(row, 1):
                        if symbol == ".":
                            symbol = " "
                        elif (row_number, seat_number) in taken:
                            symbol = "x"
                        text = text + symbol.ljust(3)
                    reply.append(text.rstrip())

            else:
                if len(session.bookings) == 0:
                    reply.append("История пуста")
                for booking in session.bookings:
                    state = booking_state(booking)
                    if state == "active":
                        caption = "активно"
                    elif state == "paid":
                        caption = "оплачено"
                    elif state == "cancelled":
                        caption = f"отменено в {format_time(booking.cancelled_at)}"
                    else:
                        caption = f"истекло в {format_time(booking.created + HOLD_MINUTES)}"
                    reply.append(f"  {format_time(booking.created)} {booking.name} → ряд {booking.row}, место {booking.seat} ({caption})")

        else:
            raise CommandError(f"неизвестная команда «{command}»")

    except CommandError as error:
        reply = [f"ОШИБКА: {error}"]

    emit(reply)
