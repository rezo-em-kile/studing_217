"""
Симулятор очереди в магазине (задача 4).

Режим 1 - покупатели из стандартного ввода (по строке «приход обслуживание»):
    python queue_sim.py [--cashiers N] [--max-queue N|none] [--close T] < customers.txt
Режим 2 - случайный поток покупателей:
    python queue_sim.py [--cashiers N] [--max-queue N|none] --seed S [--minutes M] [--interval I] [--service МИН-МАКС]
"""
import heapq
import math
import random
import re
import sys
from collections import deque

# Неотрицательное число: 2, 2.5, .5, 5., 1e1 (без знака, nan и inf не подходят)
CHISLO = r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
CHISLORE = re.compile("^" + CHISLO + "$")
DIAPAZON = re.compile("^(" + CHISLO + ")-(" + CHISLO + ")$")
CELOE = re.compile(r"^[0-9]+$")
SEEDRE = re.compile(r"^-?[0-9]+$")

OPCII = ["--cashiers", "--max-queue", "--close", "--seed", "--minutes", "--interval", "--service"]


def zavershit(tekst, kod):
    """Сообщение об ошибке в stderr (UTF-8) и выход с кодом kod."""
    sys.stderr.buffer.write(("Ошибка: " + tekst + "\n").encode("utf-8"))
    sys.exit(kod)


def chislo(tekst):
    """Строка -> число, если она записана как неотрицательное конечное число, иначе None."""
    if CHISLORE.match(tekst) is None:
        return None
    x = float(tekst)
    if not math.isfinite(x):
        return None
    return x


def simulate(lyudi, kassy, limit, zakrytie):
    """
    lyudi - список (приход, обслуживание), kassy - число кассиров, limit - максимум людей
    в очереди (None - без ограничения), zakrytie - время закрытия (None - закрытия нет).
    Возвращает словарь со статистикой.
    """
    lyudi = sorted(lyudi, key=lambda p: p[0])      # сортировка устойчивая: порядок ввода сохраняется

    svobodnye = list(range(kassy))      # куча номеров свободных касс (отсортированный список - уже куча)
    zanyatye = []                       # куча (когда освободится, номер кассы)
    ochered = deque()                   # общая очередь: (приход, обслуживание)
    chislovykh = [0] * kassy            # сколько обслужила каждая касса
    rabota = [0.0] * kassy              # суммарное время обслуживания каждой кассы

    prishlo = 0
    obsluzheno = 0
    ushlo = 0
    summaozh = 0.0
    maxozh = 0
    minozh = None
    summaobsl = 0.0
    maxochered = 0
    konets = 0       # момент, когда обслужен последний покупатель

    def nachat(k, start, prikhod, dlitelnost):
        """Касса k начинает обслуживать покупателя в момент start."""
        nonlocal obsluzheno, summaozh, maxozh, minozh, summaobsl, konets
        ozhidanie = start - prikhod
        obsluzheno += 1
        summaozh += ozhidanie
        if ozhidanie > maxozh:
            maxozh = ozhidanie
        if minozh is None or ozhidanie < minozh:
            minozh = ozhidanie
        summaobsl += dlitelnost
        chislovykh[k] += 1
        rabota[k] += dlitelnost
        konec = start + dlitelnost
        heapq.heappush(zanyatye, (konec, k))
        if konec > konets:
            konets = konec

    for prikhod, dlitelnost in lyudi:
        if zakrytie is not None and prikhod >= zakrytie:
            break       # после закрытия никого не впускают (все остальные приходят ещё позже)

        # сначала освобождаются кассы (в порядке времени, при равенстве - по номеру)
        while zanyatye and zanyatye[0][0] <= prikhod:
            moment, k = heapq.heappop(zanyatye)
            if ochered:
                a, s = ochered.popleft()
                nachat(k, moment, a, s)
            else:
                heapq.heappush(svobodnye, k)

        # потом приходит покупатель
        prishlo += 1
        if svobodnye:
            k = heapq.heappop(svobodnye)            # свободная касса с наименьшим номером
            nachat(k, prikhod, prikhod, dlitelnost)
        elif kassy == 0 or (limit is not None and len(ochered) >= limit):
            ushlo += 1                              # очередь полна - покупатель уходит
        else:
            ochered.append((prikhod, dlitelnost))
            if len(ochered) > maxochered:
                maxochered = len(ochered)

    # все пришедшие уже внутри: достраиваем обслуживание до конца
    while zanyatye:
        moment, k = heapq.heappop(zanyatye)
        if ochered:
            a, s = ochered.popleft()
            nachat(k, moment, a, s)

    if zakrytie is None:
        dlitelnost = konets
    else:
        dlitelnost = max(zakrytie, konets)

    kassiry = []
    for k in range(kassy):
        zagruzka = rabota[k] / dlitelnost if dlitelnost > 0 else 0.0
        kassiry.append([chislovykh[k], zagruzka])

    return {
        "arrived": prishlo,
        "served": obsluzheno,
        "balked": ushlo,
        "avg_wait": summaozh / obsluzheno if obsluzheno > 0 else 0.0,
        "max_wait": maxozh if obsluzheno > 0 else 0.0,
        "min_wait": minozh if obsluzheno > 0 else 0.0,
        "max_queue": maxochered,
        "avg_service": summaobsl / obsluzheno if obsluzheno > 0 else 0.0,
        "cashiers": kassiry,
    }


def tys(n):
    """Целое с пробелом между разрядами: 1442 -> '1 442'."""
    return f"{n:,}".replace(",", " ")


def minuty(x):
    return f"{x:,.1f}".replace(",", " ")


def chelovek(n):
    if n % 100 in (11, 12, 13, 14):
        return "человек"
    if n % 10 == 1:
        return "человек"
    if n % 10 in (2, 3, 4):
        return "человека"
    return "человек"


def pokupatel(n):
    if n % 10 == 1 and n % 100 != 11:
        return "покупателя"
    return "покупателей"


def report(st, seed=None):
    """Отчёт в виде списка строк."""
    if seed is None:
        zagolovok = "Результаты симуляции:"
    else:
        zagolovok = f"Результаты симуляции (семя: {seed}):"
    stroki = [
        zagolovok,
        "",
        "Общая статистика:",
        f"  Всего пришло покупателей: {tys(st['arrived'])}",
        f"  Обслужено покупателей: {tys(st['served'])}",
        f"  Ушло из-за длинной очереди: {tys(st['balked'])}",
        "",
        "Время ожидания:",
        f"  Среднее время ожидания: {minuty(st['avg_wait'])} мин",
        f"  Максимальное время ожидания: {minuty(st['max_wait'])} мин",
        f"  Минимальное время ожидания: {minuty(st['min_wait'])} мин",
        "",
        "Очередь:",
        f"  Максимальная длина очереди: {tys(st['max_queue'])} {chelovek(st['max_queue'])}",
        f"  Среднее время обслуживания: {minuty(st['avg_service'])} мин на покупателя",
        "",
        "Загрузка кассиров:",
    ]
    if len(st["cashiers"]) == 0:
        stroki.append("  кассиров нет")
    for nomer, (chislovykh, zagruzka) in enumerate(st["cashiers"], 1):
        stroki.append(f"  Кассир {nomer}: обслужил {tys(chislovykh)} {pokupatel(chislovykh)}, загрузка {zagruzka * 100:.0f}%")
    return stroki


# ---------- разбор аргументов ----------
# Параметры читаются парами «--имя значение». Неизвестный параметр, повтор, отсутствие значения,
# неверное значение и несовместимые режимы - ошибка с кодом 2.
znach = {}
args = sys.argv[1:]
i = 0
while i < len(args):
    if args[i] not in OPCII:
        zavershit(f"неизвестный аргумент «{args[i]}»", 2)
    if args[i] in znach:
        zavershit(f"параметр {args[i]} указан дважды", 2)
    if i + 1 >= len(args):
        zavershit(f"у параметра {args[i]} нет значения", 2)
    znach[args[i]] = args[i + 1]
    i += 2

sluchainyi = "--seed" in znach
if sluchainyi and "--close" in znach:
    zavershit("--close работает только при чтении покупателей из stdin (без --seed)", 2)
if not sluchainyi:
    for imya in ("--minutes", "--interval", "--service"):
        if imya in znach:
            zavershit(f"{imya} работает только в режиме со случайным потоком (с --seed)", 2)

kassy = 3
if "--cashiers" in znach:
    if CELOE.match(znach["--cashiers"]) is None:
        zavershit("--cashiers: нужно целое число не меньше 0", 2)
    kassy = int(znach["--cashiers"])

limit = 10
if "--max-queue" in znach:
    if znach["--max-queue"] == "none":
        limit = None
    elif CELOE.match(znach["--max-queue"]) is not None:
        limit = int(znach["--max-queue"])
    else:
        zavershit("--max-queue: нужно целое число не меньше 0 или none", 2)

lyudi = []
zakrytie = None

if sluchainyi:
    if SEEDRE.match(znach["--seed"]) is None:
        zavershit("--seed: нужно целое число", 2)
    seed = int(znach["--seed"])

    minut = 720.0
    if "--minutes" in znach:
        minut = chislo(znach["--minutes"])
        if minut is None:
            zavershit("--minutes: нужно число не меньше 0", 2)

    interval = 0.5
    if "--interval" in znach:
        interval = chislo(znach["--interval"])
        if interval is None or interval <= 0:
            zavershit("--interval: нужно число больше 0", 2)

    mini, maxi = 2.0, 5.0
    if "--service" in znach:
        sovpalo = DIAPAZON.match(znach["--service"])
        if sovpalo is None:
            zavershit("--service: нужен диапазон МИН-МАКС, например 2-5", 2)
        mini = float(sovpalo.group(1))
        maxi = float(sovpalo.group(2))
        if not (math.isfinite(mini) and math.isfinite(maxi)) or mini <= 0 or maxi < mini:
            zavershit("--service: время обслуживания должно быть больше 0, МИН не больше МАКС", 2)

    # случайный поток: свой генератор с зерном, глобальный random не трогаем
    generator = random.Random(seed)
    moment = 0.0
    while True:
        moment += generator.expovariate(1.0 / interval)
        if moment >= minut:
            break
        lyudi.append((moment, generator.uniform(mini, maxi)))
    zakrytie = minut
else:
    seed = None
    if "--close" in znach:
        zakrytie = chislo(znach["--close"])
        if zakrytie is None:
            zavershit("--close: нужно число не меньше 0", 2)

    nomer = 0
    for syroe in sys.stdin.buffer:
        nomer += 1
        stroka = syroe.decode("utf-8", errors="replace").strip()
        if stroka == "" or stroka.startswith("#"):
            continue
        chasti = stroka.split()
        if len(chasti) != 2:
            zavershit(f"строка {nomer}: ожидается «приход обслуживание» - два числа в минутах", 1)
        prikhod = chislo(chasti[0])
        dlitelnost = chislo(chasti[1])
        if prikhod is None or dlitelnost is None:
            zavershit(f"строка {nomer}: «{stroka}» - нужны два неотрицательных числа", 1)
        if dlitelnost <= 0:
            zavershit(f"строка {nomer}: время обслуживания должно быть больше 0", 1)
        lyudi.append((prikhod, dlitelnost))

itog = simulate(lyudi, kassy, limit, zakrytie)
sys.stdout.buffer.write("".join(s + "\n" for s in report(itog, seed)).encode("utf-8"))
