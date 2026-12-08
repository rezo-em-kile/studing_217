import heapq
import math
import random
import sys
from collections import deque
from dataclasses import dataclass
from typing import Iterable, Optional

_EVT_CASHIER_FREE = 0
_EVT_ARRIVAL = 1


def _fmt_int(value: int) -> str:
    return f"{value:,}".replace(",", " ")


def _plural_people(n: int) -> str:
    mod100 = n % 100
    mod10 = n % 10
    if 11 <= mod100 <= 14:
        return "человек"
    if mod10 in (2, 3, 4):
        return "человека"
    return "человек"


def _plural_customers_genitive(n: int) -> str:
    mod100 = n % 100
    mod10 = n % 10
    if mod10 == 1 and mod100 != 11:
        return "покупателя"
    return "покупателей"


@dataclass(slots=True)
class SimConfig:
    cashiers: int = 3
    max_queue: Optional[int] = 10
    close_time: Optional[float] = None
    seed: Optional[int] = None
    minutes: float = 720.0
    interval: float = 0.5
    service_min: float = 2.0
    service_max: float = 5.0


@dataclass(slots=True)
class CustomerArrival:
    seq_id: int
    arrival_time: float
    service_duration: float


@dataclass(slots=True)
class SimStats:
    arrived: int
    served: int
    balked: int
    avg_wait: float
    max_wait: float
    min_wait: float
    max_queue_len: int
    avg_service: float
    cashier_served: list[int]
    cashier_load_pct: list[float]


def _parse_non_neg_int(raw: str, flag_name: str) -> int:
    if not raw.isdigit():
        raise ValueError(f"флаг {flag_name} ожидает целое неотрицательное число, получено '{raw}'")
    return int(raw)


def _parse_finite_float(raw: str, flag_name: str) -> float:
    try:
        val = float(raw)
    except ValueError as err:
        raise ValueError(f"флаг {flag_name} ожидает число, получено '{raw}'") from err
    if not math.isfinite(val):
        raise ValueError(f"флаг {flag_name} не принимает бесконечность или NaN")
    return val


def parse_cli_args(argv: list[str]) -> SimConfig:
    cfg = SimConfig()
    seen_flags: set[str] = set()
    random_only_flags: list[str] = []

    def mark_flag(name: str) -> None:
        if name in seen_flags:
            raise ValueError(f"повторяющийся параметр {name}")
        seen_flags.add(name)

    idx = 0
    while idx < len(argv):
        token = argv[idx]
        if token == "--cashiers":
            mark_flag(token)
            if idx + 1 >= len(argv):
                raise ValueError("параметр --cashiers требует значение")
            cfg.cashiers = _parse_non_neg_int(argv[idx + 1], "--cashiers")
            idx += 2
        elif token == "--max-queue":
            mark_flag(token)
            if idx + 1 >= len(argv):
                raise ValueError("параметр --max-queue требует значение")
            val_str = argv[idx + 1]
            if val_str == "none":
                cfg.max_queue = None
            else:
                cfg.max_queue = _parse_non_neg_int(val_str, "--max-queue")
            idx += 2
        elif token == "--close":
            mark_flag(token)
            if idx + 1 >= len(argv):
                raise ValueError("параметр --close требует значение")
            close_val = _parse_finite_float(argv[idx + 1], "--close")
            if close_val < 0:
                raise ValueError("время закрытия --close не может быть отрицательным")
            cfg.close_time = close_val
            idx += 2
        elif token == "--seed":
            mark_flag(token)
            if idx + 1 >= len(argv):
                raise ValueError("параметр --seed требует значение")
            raw_seed = argv[idx + 1]
            try:
                cfg.seed = int(raw_seed)
            except ValueError as err:
                raise ValueError(f"некорректное зерно --seed: '{raw_seed}'") from err
            idx += 2
        elif token == "--minutes":
            mark_flag(token)
            random_only_flags.append(token)
            if idx + 1 >= len(argv):
                raise ValueError("параметр --minutes требует значение")
            mins = _parse_finite_float(argv[idx + 1], "--minutes")
            if mins < 0:
                raise ValueError("время работы --minutes не может быть отрицательным")
            cfg.minutes = mins
            idx += 2
        elif token == "--interval":
            mark_flag(token)
            random_only_flags.append(token)
            if idx + 1 >= len(argv):
                raise ValueError("параметр --interval требует значение")
            inter = _parse_finite_float(argv[idx + 1], "--interval")
            if inter <= 0:
                raise ValueError("интервал --interval должен быть положительным")
            cfg.interval = inter
            idx += 2
        elif token == "--service":
            mark_flag(token)
            random_only_flags.append(token)
            if idx + 1 >= len(argv):
                raise ValueError("параметр --service требует значение")
            spec = argv[idx + 1]
            if "-" not in spec or spec.startswith("-"):
                raise ValueError(f"неверный формат интервала --service: '{spec}'")
            left_s, right_s = spec.split("-", 1)
            s_min = _parse_finite_float(left_s, "--service")
            s_max = _parse_finite_float(right_s, "--service")
            if s_min <= 0 or s_max < s_min:
                raise ValueError(f"недопустимый диапазон обслуживания '{spec}'")
            cfg.service_min = s_min
            cfg.service_max = s_max
            idx += 2
        else:
            raise ValueError(f"неизвестный или лишний аргумент '{token}'")

    if cfg.seed is None and random_only_flags:
        raise ValueError(f"параметр {random_only_flags[0]} допустим только вместе с --seed")
    if cfg.seed is not None and "--close" in seen_flags:
        raise ValueError("параметр --close не используется в режиме --seed")

    if cfg.seed is not None:
        cfg.close_time = cfg.minutes

    return cfg


def parse_stdin_customers(lines: Iterable[str]) -> list[CustomerArrival]:
    customers: list[CustomerArrival] = []
    for line_num, raw in enumerate(lines, start=1):
        if line_num == 1 and raw.startswith("\ufeff"):
            raw = raw[1:]
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        parts = stripped.split()
        if len(parts) != 2:
            raise RuntimeError(f"строка {line_num}: ожидалось ровно два числа")
        try:
            arr = _parse_finite_float(parts[0], "приход")
            srv = _parse_finite_float(parts[1], "обслуживание")
        except ValueError as err:
            raise RuntimeError(f"строка {line_num}: {err}") from err
        if arr < 0 or srv <= 0:
            raise RuntimeError(f"строка {line_num}: недопустимые значения времени")
        customers.append(CustomerArrival(seq_id=len(customers), arrival_time=arr, service_duration=srv))

    customers.sort(key=lambda item: (item.arrival_time, item.seq_id))
    return customers


def generate_poisson_customers(cfg: SimConfig) -> list[CustomerArrival]:
    assert cfg.seed is not None
    rng = random.Random(cfg.seed)
    rate = 1.0 / cfg.interval
    current_t = 0.0
    generated: list[CustomerArrival] = []

    while True:
        current_t += rng.expovariate(rate)
        if current_t >= cfg.minutes:
            break
        srv = rng.uniform(cfg.service_min, cfg.service_max)
        generated.append(CustomerArrival(seq_id=len(generated), arrival_time=current_t, service_duration=srv))

    return generated


class StoreSimulator:
    def __init__(self, cfg: SimConfig, customers: list[CustomerArrival]) -> None:
        self._cfg = cfg
        self._customers = customers

    def run(self) -> SimStats:
        admitted: list[CustomerArrival] = []
        for cust in self._customers:
            if self._cfg.close_time is not None and cust.arrival_time >= self._cfg.close_time:
                continue
            admitted.append(cust)

        n_cashiers = self._cfg.cashiers
        idle_cashiers: list[int] = list(range(n_cashiers))
        heapq.heapify(idle_cashiers)

        # События: (время, тип_события, вторичный_ключ, объект_покупателя)
        events: list[tuple[float, int, int, Optional[CustomerArrival]]] = [
            (cust.arrival_time, _EVT_ARRIVAL, cust.seq_id, cust) for cust in admitted
        ]
        heapq.heapify(events)

        wait_line: deque[CustomerArrival] = deque()
        cashier_served = [0] * n_cashiers
        cashier_busy_time = [0.0] * n_cashiers

        served_count = 0
        balked_count = 0
        total_wait = 0.0
        total_service = 0.0
        max_wait = 0.0
        min_wait = math.inf
        max_q_len = 0
        last_finish_time = 0.0

        def assign_to_cashier(cashier_idx: int, now: float, cust: CustomerArrival) -> None:
            nonlocal served_count, total_wait, total_service, max_wait, min_wait, last_finish_time
            wait_dur = now - cust.arrival_time
            served_count += 1
            total_wait += wait_dur
            total_service += cust.service_duration
            if wait_dur > max_wait:
                max_wait = wait_dur
            if wait_dur < min_wait:
                min_wait = wait_dur

            finish_t = now + cust.service_duration
            if finish_t > last_finish_time:
                last_finish_time = finish_t

            cashier_served[cashier_idx] += 1
            cashier_busy_time[cashier_idx] += cust.service_duration
            heapq.heappush(events, (finish_t, _EVT_CASHIER_FREE, cashier_idx, None))

        while events:
            now, evt_type, secondary, cust = heapq.heappop(events)
            if evt_type == _EVT_CASHIER_FREE:
                cashier_idx = secondary
                if wait_line:
                    next_cust = wait_line.popleft()
                    assign_to_cashier(cashier_idx, now, next_cust)
                else:
                    heapq.heappush(idle_cashiers, cashier_idx)
            else:
                assert cust is not None
                if idle_cashiers:
                    free_idx = heapq.heappop(idle_cashiers)
                    assign_to_cashier(free_idx, now, cust)
                elif n_cashiers > 0 and (self._cfg.max_queue is None or len(wait_line) < self._cfg.max_queue):
                    wait_line.append(cust)
                    if len(wait_line) > max_q_len:
                        max_q_len = len(wait_line)
                else:
                    balked_count += 1

        if served_count == 0:
            avg_wait = 0.0
            max_wait = 0.0
            min_wait = 0.0
            avg_service = 0.0
        else:
            avg_wait = total_wait / served_count
            avg_service = total_service / served_count

        work_horizon = last_finish_time
        if self._cfg.close_time is not None and self._cfg.close_time > work_horizon:
            work_horizon = self._cfg.close_time

        load_pct: list[float] = []
        for idx in range(n_cashiers):
            if work_horizon <= 0.0:
                load_pct.append(0.0)
            else:
                load_pct.append((cashier_busy_time[idx] / work_horizon) * 100.0)

        return SimStats(
            arrived=len(admitted),
            served=served_count,
            balked=balked_count,
            avg_wait=avg_wait,
            max_wait=max_wait,
            min_wait=min_wait,
            max_queue_len=max_q_len,
            avg_service=avg_service,
            cashier_served=cashier_served,
            cashier_load_pct=load_pct,
        )


def format_simulation_report(cfg: SimConfig, stats: SimStats) -> str:
    title = (
        f"Результаты симуляции (семя: {cfg.seed}):"
        if cfg.seed is not None
        else "Результаты симуляции:"
    )
    lines = [
        title,
        "",
        "Общая статистика:",
        f"  Всего пришло покупателей: {_fmt_int(stats.arrived)}",
        f"  Обслужено покупателей: {_fmt_int(stats.served)}",
        f"  Ушло из-за длинной очереди: {_fmt_int(stats.balked)}",
        "",
        "Время ожидания:",
        f"  Среднее время ожидания: {stats.avg_wait:.1f} мин",
        f"  Максимальное время ожидания: {stats.max_wait:.1f} мин",
        f"  Минимальное время ожидания: {stats.min_wait:.1f} мин",
        "",
        "Очередь:",
        f"  Максимальная длина очереди: {_fmt_int(stats.max_queue_len)} {_plural_people(stats.max_queue_len)}",
        f"  Среднее время обслуживания: {stats.avg_service:.1f} мин на покупателя",
        "",
        "Загрузка кассиров:",
    ]

    if not stats.cashier_served:
        lines.append("  кассиров нет")
    else:
        for idx, (cnt, pct) in enumerate(zip(stats.cashier_served, stats.cashier_load_pct), start=1):
            lines.append(
                f"  Кассир {idx}: обслужил {_fmt_int(cnt)} {_plural_customers_genitive(cnt)}, загрузка {pct:.0f}%"
            )

    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    cli_args = sys.argv[1:] if argv is None else argv
    try:
        cfg = parse_cli_args(cli_args)
    except ValueError as err:
        print(f"Ошибка: {err}", file=sys.stderr)
        return 2

    try:
        if cfg.seed is not None:
            customers = generate_poisson_customers(cfg)
        else:
            customers = parse_stdin_customers(sys.stdin)
    except RuntimeError as err:
        print(f"Ошибка: {err}", file=sys.stderr)
        return 1

    simulator = StoreSimulator(cfg, customers)
    stats = simulator.run()
    print(format_simulation_report(cfg, stats))
    return 0


if __name__ == "__main__":
    sys.exit(main())

# TODO: отладочный дамп

# TODO: логирование