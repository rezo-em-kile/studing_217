import sys
import time
from dataclasses import dataclass
from typing import Optional

_TOMBSTONE = object()


def _fnv1a_hash(text: str) -> int:
    h = 2166136261
    for ch in text:
        h ^= ord(ch)
        h = (h * 16777619) & 0xFFFFFFFF
    return h


def _format_int(number: int) -> str:
    return f"{number:,}".replace(",", " ")


@dataclass(slots=True)
class _LruNode:
    sku: str
    title: str
    prev: Optional["_LruNode"] = None
    next: Optional["_LruNode"] = None


class OpenAddressingLruCache:
    def __init__(self, capacity: int) -> None:
        self.capacity = capacity
        self._table_size = 16
        self._slots: list[object] = [None] * self._table_size
        self._active_count = 0
        self._occupied_count = 0  # активные + tombstones

        self._head = _LruNode("", "")
        self._tail = _LruNode("", "")
        self._head.next = self._tail
        self._tail.prev = self._head

    def __len__(self) -> int:
        return self._active_count

    def _detach(self, node: _LruNode) -> None:
        assert node.prev is not None and node.next is not None
        node.prev.next = node.next
        node.next.prev = node.prev

    def _insert_front(self, node: _LruNode) -> None:
        first = self._head.next
        assert first is not None
        node.prev = self._head
        node.next = first
        self._head.next = node
        first.prev = node

    def _probe_slot(self, key: str) -> tuple[int, bool]:
        mask = self._table_size - 1
        idx = _fnv1a_hash(key) & mask
        first_tombstone = -1

        while True:
            cell = self._slots[idx]
            if cell is None:
                return (first_tombstone if first_tombstone != -1 else idx), False
            if cell is _TOMBSTONE:
                if first_tombstone == -1:
                    first_tombstone = idx
            elif isinstance(cell, _LruNode) and cell.sku == key:
                return idx, True
            idx = (idx + 1) & mask

    def _rehash(self, new_size: int) -> None:
        old_slots = self._slots
        self._table_size = new_size
        self._slots = [None] * new_size
        self._occupied_count = 0
        mask = new_size - 1

        for cell in old_slots:
            if isinstance(cell, _LruNode):
                idx = _fnv1a_hash(cell.sku) & mask
                while self._slots[idx] is not None:
                    idx = (idx + 1) & mask
                self._slots[idx] = cell
                self._occupied_count += 1

    def get(self, key: str) -> Optional[str]:
        idx, found = self._probe_slot(key)
        if not found:
            return None
        node = self._slots[idx]
        assert isinstance(node, _LruNode)
        self._detach(node)
        self._insert_front(node)
        return node.title

    def put(self, key: str, value: str) -> None:
        idx, found = self._probe_slot(key)
        if found:
            node = self._slots[idx]
            assert isinstance(node, _LruNode)
            node.title = value
            self._detach(node)
            self._insert_front(node)
            return

        if self._active_count >= self.capacity:
            evicted = self._tail.prev
            assert evicted is not None and evicted is not self._head
            self.delete(evicted.sku)
            idx, _ = self._probe_slot(key)

        if (self._occupied_count + 1) * 10 > self._table_size * 6:
            self._rehash(self._table_size * 2)
            idx, _ = self._probe_slot(key)

        was_empty = self._slots[idx] is None
        node = _LruNode(key, value)
        self._slots[idx] = node
        self._active_count += 1
        if was_empty:
            self._occupied_count += 1
        self._insert_front(node)

    def delete(self, key: str) -> bool:
        idx, found = self._probe_slot(key)
        if not found:
            return False
        node = self._slots[idx]
        assert isinstance(node, _LruNode)
        self._detach(node)
        self._slots[idx] = _TOMBSTONE
        self._active_count -= 1
        return True

    def recent_keys(self) -> list[str]:
        keys: list[str] = []
        curr = self._head.next
        while curr is not None and curr is not self._tail:
            keys.append(curr.sku)
            curr = curr.next
        return keys


def _parse_cli(argv: list[str]) -> tuple[str, int, float]:
    catalog_file: Optional[str] = None
    max_items = 1000
    delay_sec = 0.0
    pos = 0

    while pos < len(argv):
        token = argv[pos]
        if token == "--size":
            if pos + 1 >= len(argv):
                raise ValueError("параметр --size требует целое число")
            raw_size = argv[pos + 1]
            if not raw_size.isdigit() or int(raw_size) <= 0:
                raise ValueError(f"некорректное значение --size: '{raw_size}'")
            max_items = int(raw_size)
            pos += 2
        elif token == "--delay":
            if pos + 1 >= len(argv):
                raise ValueError("параметр --delay требует число секунд")
            raw_delay = argv[pos + 1]
            try:
                delay_sec = float(raw_delay)
            except ValueError as err:
                raise ValueError(f"некорректное значение --delay: '{raw_delay}'") from err
            if delay_sec < 0 or delay_sec != delay_sec:
                raise ValueError("задержка --delay не может быть отрицательной")
            pos += 2
        elif token.startswith("-"):
            raise ValueError(f"неизвестный флаг '{token}'")
        else:
            if catalog_file is not None:
                raise ValueError("указано более одного файла каталога")
            catalog_file = token
            pos += 1

    if catalog_file is None:
        raise ValueError("не указан файл каталога")

    return catalog_file, max_items, delay_sec


def _load_catalog(path: str) -> dict[str, str]:
    items: dict[str, str] = {}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for line_no, raw in enumerate(fh, start=1):
                if line_no == 1 and raw.startswith("\ufeff"):
                    raw = raw[1:]
                stripped = raw.strip()
                if not stripped:
                    continue
                if ";" not in raw:
                    raise RuntimeError(f"строка {line_no} каталога не содержит разделитель ';'")
                sku_part, title_part = raw.split(";", 1)
                sku = sku_part.strip()
                title = title_part.strip()
                if not sku:
                    raise RuntimeError(f"строка {line_no} каталога содержит пустой артикул")
                items[sku] = title
    except OSError as err:
        raise RuntimeError(f"не удалось открыть каталог '{path}': {err}") from err
    return items


def _execute_command(
    raw_line: str,
    cache: OpenAddressingLruCache,
    catalog: dict[str, str],
    delay_sec: float,
) -> Optional[str]:
    stripped = raw_line.strip()
    if not stripped:
        return None

    parts = stripped.split(None, 1)
    cmd = parts[0]
    rest = parts[1].strip() if len(parts) > 1 else ""

    if cmd == "list":
        if rest:
            return "ОШИБКА: команда list не принимает аргументов"
        keys = cache.recent_keys()
        header = f"Список ({_format_int(len(keys))} из {_format_int(cache.capacity)}):"
        if not keys:
            return f"{header} пусто"
        return f"{header} {', '.join(keys)}"

    if cmd == "get":
        if not rest:
            return "ОШИБКА: не указан артикул для get"
        cached_val = cache.get(rest)
        if cached_val is not None:
            return f'{rest}: "{cached_val}"'
        if delay_sec > 0:
            time.sleep(delay_sec)
        if rest in catalog:
            found_val = catalog[rest]
            cache.put(rest, found_val)
            return f'{rest}: "{found_val}"'
        return f"{rest}: [товар не найден]"

    if cmd == "put":
        if ";" not in rest:
            return "ОШИБКА: команда put должна содержать разделитель ';'"
        sku_raw, val_raw = rest.split(";", 1)
        sku = sku_raw.strip()
        val = val_raw.strip()
        if not sku or not val:
            return "ОШИБКА: артикул и описание товара в put не могут быть пустыми"
        cache.put(sku, val)
        return f"{sku}: сохранено"

    if cmd == "del":
        if not rest:
            return "ОШИБКА: не указан артикул для del"
        removed = cache.delete(rest)
        return f"{rest}: {'удалено' if removed else 'не найдено в кэше'}"

    return f"ОШИБКА: неизвестная команда '{cmd}'"


def main(argv: list[str] | None = None) -> int:
    cli_args = sys.argv[1:] if argv is None else argv
    try:
        catalog_path, capacity, delay_sec = _parse_cli(cli_args)
    except ValueError as err:
        print(f"Ошибка: {err}", file=sys.stderr)
        return 2

    try:
        catalog = _load_catalog(catalog_path)
    except RuntimeError as err:
        print(f"Ошибка: {err}", file=sys.stderr)
        return 1

    cache = OpenAddressingLruCache(capacity)
    for idx, line in enumerate(sys.stdin, start=1):
        if idx == 1 and line.startswith("\ufeff"):
            line = line[1:]
        response = _execute_command(line, cache, catalog, delay_sec)
        if response is not None:
            print(response)

    return 0


if __name__ == "__main__":
    sys.exit(main())