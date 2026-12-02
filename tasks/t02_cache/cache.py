import sys
import time
from dataclasses import dataclass
from typing import Optional


def _poly_hash(text: str) -> int:
    acc = 0
    for ch in text:
        acc = (acc * 131 + ord(ch)) & 0xFFFFFFFF
    return acc


def _format_int(number: int) -> str:
    return f"{number:,}".replace(",", " ")


@dataclass(slots=True)
class _CatalogEntry:
    sku: str
    title: str
    next_entry: Optional["_CatalogEntry"] = None


class CatalogChainStore:
    def __init__(self) -> None:
        self._bucket_count = 64
        self._buckets: list[Optional[_CatalogEntry]] = [None] * self._bucket_count
        self._count = 0

    def _rehash(self, new_count: int) -> None:
        old_buckets = self._buckets
        self._bucket_count = new_count
        self._buckets = [None] * new_count
        mask = new_count - 1
        for head in old_buckets:
            curr = head
            while curr is not None:
                nxt = curr.next_entry
                idx = _poly_hash(curr.sku) & mask
                curr.next_entry = self._buckets[idx]
                self._buckets[idx] = curr
                curr = nxt

    def set_item(self, key: str, val: str) -> None:
        idx = _poly_hash(key) & (self._bucket_count - 1)
        curr = self._buckets[idx]
        while curr is not None:
            if curr.sku == key:
                curr.title = val
                return
            curr = curr.next_entry
        if self._count >= self._bucket_count:
            self._rehash(self._bucket_count * 2)
            idx = _poly_hash(key) & (self._bucket_count - 1)
        self._buckets[idx] = _CatalogEntry(key, val, self._buckets[idx])
        self._count += 1

    def find_item(self, key: str) -> Optional[str]:
        idx = _poly_hash(key) & (self._bucket_count - 1)
        curr = self._buckets[idx]
        while curr is not None:
            if curr.sku == key:
                return curr.title
            curr = curr.next_entry
        return None


@dataclass(slots=True)
class _ChainItem:
    sku: str
    title: str
    bucket_next: Optional["_ChainItem"] = None
    lru_prev: Optional["_ChainItem"] = None
    lru_next: Optional["_ChainItem"] = None


class ChainingLruCache:
    def __init__(self, capacity: int) -> None:
        self.capacity = capacity
        self._bucket_count = 16
        self._buckets: list[Optional[_ChainItem]] = [None] * self._bucket_count
        self._size = 0

        self._head = _ChainItem("", "")
        self._tail = _ChainItem("", "")
        self._head.lru_next = self._tail
        self._tail.lru_prev = self._head

    def _detach_lru(self, node: _ChainItem) -> None:
        assert node.lru_prev is not None and node.lru_next is not None
        node.lru_prev.lru_next = node.lru_next
        node.lru_next.lru_prev = node.lru_prev

    def _push_front_lru(self, node: _ChainItem) -> None:
        first = self._head.lru_next
        assert first is not None
        node.lru_prev = self._head
        node.lru_next = first
        self._head.lru_next = node
        first.lru_prev = node

    def _find_node(self, key: str) -> Optional[_ChainItem]:
        idx = _poly_hash(key) & (self._bucket_count - 1)
        curr = self._buckets[idx]
        while curr is not None:
            if curr.sku == key:
                return curr
            curr = curr.bucket_next
        return None

    def _resize_buckets(self, new_count: int) -> None:
        old_buckets = self._buckets
        self._bucket_count = new_count
        self._buckets = [None] * new_count
        mask = new_count - 1

        for head_node in old_buckets:
            curr = head_node
            while curr is not None:
                nxt = curr.bucket_next
                idx = _poly_hash(curr.sku) & mask
                curr.bucket_next = self._buckets[idx]
                self._buckets[idx] = curr
                curr = nxt

    def get(self, key: str) -> Optional[str]:
        node = self._find_node(key)
        if node is None:
            return None
        self._detach_lru(node)
        self._push_front_lru(node)
        return node.title

    def put(self, key: str, value: str) -> None:
        existing = self._find_node(key)
        if existing is not None:
            existing.title = value
            self._detach_lru(existing)
            self._push_front_lru(existing)
            return

        if self._size >= self.capacity:
            oldest = self._tail.lru_prev
            assert oldest is not None and oldest is not self._head
            self.delete(oldest.sku)

        if self._size >= self._bucket_count:
            self._resize_buckets(self._bucket_count * 2)

        idx = _poly_hash(key) & (self._bucket_count - 1)
        node = _ChainItem(sku=key, title=value, bucket_next=self._buckets[idx])
        self._buckets[idx] = node
        self._size += 1
        self._push_front_lru(node)

    def delete(self, key: str) -> bool:
        idx = _poly_hash(key) & (self._bucket_count - 1)
        prev_in_bucket: Optional[_ChainItem] = None
        curr = self._buckets[idx]

        while curr is not None:
            if curr.sku == key:
                if prev_in_bucket is None:
                    self._buckets[idx] = curr.bucket_next
                else:
                    prev_in_bucket.bucket_next = curr.bucket_next
                self._detach_lru(curr)
                self._size -= 1
                return True
            prev_in_bucket = curr
            curr = curr.bucket_next
        return False

    def recent_keys(self) -> list[str]:
        result: list[str] = []
        curr = self._head.lru_next
        while curr is not None and curr is not self._tail:
            result.append(curr.sku)
            curr = curr.lru_next
        return result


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


def _load_catalog(path: str) -> CatalogChainStore:
    store = CatalogChainStore()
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
                store.set_item(sku, title)
    except OSError as err:
        raise RuntimeError(f"не удалось открыть каталог '{path}': {err}") from err
    return store


def _execute_command(
    raw_line: str,
    cache: ChainingLruCache,
    catalog: CatalogChainStore,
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
        found_val = catalog.find_item(rest)
        if found_val is not None:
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

    cache = ChainingLruCache(capacity)
    for idx, line in enumerate(sys.stdin, start=1):
        if idx == 1 and line.startswith("\ufeff"):
            line = line[1:]
        response = _execute_command(line, cache, catalog, delay_sec)
        if response is not None:
            print(response)

    return 0


if __name__ == "__main__":
    sys.exit(main())