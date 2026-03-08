#!/usr/bin/env python3
"""
Утилита для разделения JSON-файлов с массивами верхнего уровня.
Поддерживаются:
  - корневой объект с несколькими массивами-значениями
  - корневой массив (обозначается как '$')

Возможности:
  - Просмотр структуры JSON
  - Подсчёт количества элементов во всех массивах верхнего уровня
  - Разделение всех массивов на несколько частей
    (каждый массив сохраняется в отдельную серию файлов)

Все операции потоковые, не требуют загрузки всего файла в память.
Выходные JSON-файлы сохраняются в кодировке UTF-8, но все символы вне ASCII
кодируются escape-последовательностями \\uXXXX (ensure_ascii=True).

ПОДДЕРЖИВАЕМАЯ СТРУКТУРА JSON:
    root (object)
    ├── <array1> (array)  - массивы верхнего уровня (любое количество)
    ├── <array2> (array)
    └── <scalar_fields>   - скалярные поля

Каждый массив разбивается отдельно, скалярные поля включаются в каждый файл.

Использование:
    python json_split.py <файл.json> [команда] [опции]

Команды:
    --structure, -t           показать структуру JSON и выйти
    --stats, -s               подсчитать количество элементов во всех массивах
    --split, -d               выполнить разбиение всех массивов

Опции:
    --array PATH, -a PATH     путь к конкретному массиву (опционально)
    --items N, -n N           количество элементов в одном выходном файле (по умолчанию 1000)
    --prefix PREFIX, -p PREFIX  префикс имён выходных файлов (по умолчанию "part")
    --verbose, -v             включить подробный вывод хода выполнения (по умолчанию вывод минимален)
                                Файлы будут иметь имена вида "имя_префикс_XXXX.json"
"""

import sys
import os

# Проверка наличия требуемых библиотек
try:
    import ijson
except ImportError:
    print("Ошибка: не найдена библиотека 'ijson'.")
    print("Для установки выполните команду:")
    print("  pip install -r requirements.txt")
    print("или:")
    print("  pip install ijson")
    sys.exit(1)

import json
import argparse
import copy
import decimal
import io
from collections import defaultdict
from typing import Any, Dict, Set, List

# Устанавливаем UTF-8 для stdout в Windows
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

# Глобальный флаг verbose (по умолчанию выключен - тихий режим)
VERBOSE = False
QUIET = False

def log(message: str, end: str = '\n', force: bool = False):
    """Вывод сообщения о ходе выполнения, если включён режим verbose."""
    if VERBOSE or force:
        print(message, end=end, flush=True)

def result(message: str, end: str = '\n'):
    """Вывод результата (всегда, если не включён режим quiet для split)."""
    print(message, end=end, flush=True)

# ----------------------------------------------------------------------
# Пользовательский кодировщик JSON для поддержки Decimal
# ----------------------------------------------------------------------

class DecimalEncoder(json.JSONEncoder):
    """JSON-кодировщик, преобразующий decimal.Decimal в int или float."""
    def default(self, obj):
        if isinstance(obj, decimal.Decimal):
            # Если число целое (нет дробной части), преобразуем в int
            if obj % 1 == 0:
                return int(obj)
            # Иначе возвращаем как float
            return float(obj)
        return super().default(obj)

# ----------------------------------------------------------------------
# Функции для просмотра структуры (универсальные)
# ----------------------------------------------------------------------

def generalize_path(prefix: str) -> str:
    """Заменяет 'item' на '*' для обобщения путей в массивах."""
    if not prefix:
        return ''
    parts = prefix.split('.')
    parts = ['*' if p == 'item' else p for p in parts]
    return '.'.join(parts)

def _format_type(types_set: Set[str]) -> str:
    """Преобразует внутренние типы ijson в понятные названия."""
    type_map = {
        'start_map': 'object',
        'start_array': 'array',
        'number': 'number',
        'string': 'string',
        'boolean': 'boolean',
        'null': 'null'
    }
    formatted = [type_map.get(t, t) for t in types_set]
    return ' | '.join(sorted(set(formatted))) or 'unknown'

def build_tree(paths: Dict[str, Set[str]]) -> Dict:
    """Строит дерево из собранных путей и типов."""
    root = {'name': 'root', 'type': None, 'children': {}}
    if '' in paths:
        root['type'] = _format_type(paths[''])
    for path, types in paths.items():
        if path == '':
            continue
        parts = path.split('.')
        current = root
        for i, part in enumerate(parts):
            if part not in current['children']:
                node_type = None
                if i == len(parts) - 1:
                    node_type = _format_type(types)
                else:
                    parent_path = '.'.join(parts[:i+1])
                    if parent_path in paths:
                        node_type = _format_type(paths[parent_path])
                current['children'][part] = {
                    'name': part,
                    'type': node_type,
                    'children': {}
                }
            current = current['children'][part]
    return root

def print_tree(node, prefix='', is_last=True, is_root=True):
    """Рекурсивно выводит дерево."""
    if is_root:
        result(f"root ({node['type']})")
    else:
        connector = '└── ' if is_last else '├── '
        result(f"{prefix}{connector}{node['name']} ({node['type']})")
        prefix += '    ' if is_last else '│   '
    children = list(node['children'].items())
    for i, (_, child) in enumerate(children):
        last = (i == len(children) - 1)
        print_tree(child, prefix, last, False)

def show_json_structure(filename: str):
    """Анализирует JSON-файл и выводит его структуру."""
    paths = defaultdict(set)
    try:
        with open(filename, 'rb') as f:
            parser = ijson.parse(f)
            for prefix, event, value in parser:
                if event in ('start_map', 'start_array', 'number', 'string', 'boolean', 'null'):
                    gen_path = generalize_path(prefix)
                    paths[gen_path].add(event)
    except FileNotFoundError:
        log(f"Ошибка: файл '{filename}' не найден.", force=True)
        sys.exit(1)
    except ijson.JSONError as e:
        log(f"Ошибка при разборе JSON: {e}", force=True)
        sys.exit(1)

    if not paths:
        log("Файл пуст или не содержит данных.", force=True)
        return

    tree = build_tree(paths)
    print_tree(tree)

# ----------------------------------------------------------------------
# Функция для поиска всех массивов верхнего уровня
# ----------------------------------------------------------------------

def find_top_level_arrays(input_file: str) -> List[str]:
    """
    Анализирует JSON и возвращает список имён всех массивов на верхнем уровне.
    Для корневого массива возвращается специальное имя '$'.
    """
    array_paths = set()
    try:
        with open(input_file, 'rb') as f:
            parser = ijson.parse(f)
            for prefix, event, value in parser:
                if event == 'start_array':
                    array_paths.add(prefix)
    except ijson.JSONError as e:
        raise RuntimeError(f"Ошибка при разборе JSON: {e}")

    # Фильтруем пути верхнего уровня (без точек)
    top_level = []
    for path in array_paths:
        if path == '':
            top_level.append('$')  # корневой массив
        elif '.' not in path:
            top_level.append(path)

    # Выводим количество массивов только в verbose режиме
    if VERBOSE:
        result(f"найдено массивов: {len(top_level)}")
    return top_level

# ----------------------------------------------------------------------
# Функция для сбора остальных полей (исключая все массивы верхнего уровня)
# ----------------------------------------------------------------------

def build_other_data_excluding_arrays(input_file: str, arrays_to_exclude: List[str]) -> Dict:
    """
    Строит объект, содержащий все данные из input_file,
    за исключением поддеревьев, соответствующих ключам из arrays_to_exclude
    (ключи должны быть на верхнем уровне). Корневой массив ('$') не является ключом,
    поэтому игнорируется в этом списке.
    Возвращает словарь с остальными полями.
    """
    # Преобразуем в множество для быстрого поиска, исключая '$'
    exclude_set = set(key for key in arrays_to_exclude if key != '$')

    stack = []
    current_key = None
    ignore_depth = 0
    ignore_next_container = False
    root = None
    
    log("Сбор остальных полей (без массивов)...", end=' ')

    with open(input_file, 'rb') as f:
        parser = ijson.parse(f)
        for prefix, event, value in parser:
            # Если внутри игнорируемого поддерева
            if ignore_depth > 0:
                if event in ('start_map', 'start_array'):
                    ignore_depth += 1
                elif event in ('end_map', 'end_array'):
                    ignore_depth -= 1
                continue

            # Если есть флаг ожидания начала игнорируемого контейнера
            if ignore_next_container:
                if event in ('start_map', 'start_array'):
                    ignore_depth = 1
                    ignore_next_container = False
                    continue
                else:
                    raise RuntimeError(
                        f"Ожидался контейнер (объект или массив) для исключаемого ключа, "
                        f"но получено событие {event} со значением {value}."
                    )

            if event == 'map_key':
                # Если это ключ верхнего уровня и он в exclude_set
                if not prefix and value in exclude_set:
                    ignore_next_container = True
                    continue
                else:
                    current_key = value

            elif event == 'start_map':
                new_dict = {}
                if stack:
                    parent = stack[-1]
                    if isinstance(parent, dict):
                        parent[current_key] = new_dict
                    else:
                        parent.append(new_dict)
                else:
                    root = new_dict
                stack.append(new_dict)
                current_key = None

            elif event == 'start_array':
                new_list = []
                if stack:
                    parent = stack[-1]
                    if isinstance(parent, dict):
                        parent[current_key] = new_list
                    else:
                        parent.append(new_list)
                else:
                    root = new_list
                stack.append(new_list)
                current_key = None

            elif event == 'end_map' or event == 'end_array':
                if not stack:
                    raise RuntimeError(
                        f"Ошибка структуры: получен {event} для пути '{prefix}', "
                        f"но стек контейнеров пуст. Проверьте корректность JSON."
                    )
                stack.pop()

            elif event in ('number', 'string', 'boolean', 'null'):
                if stack:
                    parent = stack[-1]
                    if isinstance(parent, dict):
                        parent[current_key] = value
                    else:
                        parent.append(value)
                else:
                    root = value
                current_key = None

    log("Остальные поля собраны.")
    return root

# ----------------------------------------------------------------------
# Функции для подсчёта и разбиения
# ----------------------------------------------------------------------

def count_array_items(input_file: str, array_key: str, show_progress: bool = True) -> int:
    """Подсчитывает количество элементов в массиве."""
    if array_key == '$':
        items_path = 'item'  # корневой массив
    else:
        items_path = array_key + '.item'

    count = 0
    if show_progress:
        log(f"Подсчёт элементов в массиве '{array_key}'...", end=' ')
    with open(input_file, 'rb') as f:
        items = ijson.items(f, items_path)
        for _ in items:
            count += 1
    if show_progress:
        log(f"{count}")
    return count

def _write_part(obj: Any, part_num: int, file_prefix: str) -> None:
    """
    Записывает объект в JSON-файл.
    file_prefix - полный префикс имени файла (включает имя массива).
    Кодировка UTF-8, но все не-ASCII символы экранируются (ensure_ascii=True).
    Используется пользовательский кодировщик DecimalEncoder для поддержки Decimal.
    """
    filename = f"{file_prefix}_{part_num:04d}.json"
    try:
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(obj, f, ensure_ascii=True, indent=2, cls=DecimalEncoder)
        log(f"Создан {filename}")
    except IOError as e:
        log(f"Ошибка при записи файла {filename}: {e}", force=True)
        sys.exit(1)

def split_single_array(input_file: str, array_key: str, base_other_data: Dict,
                       items_per_file: int, output_prefix: str) -> None:
    """
    Разбивает один массив (array_key), используя готовую основу base_other_data
    (которая уже не содержит этот массив и другие массивы).
    Для корневого массива base_other_data должна быть пустым словарём.
    """
    if array_key == '$':
        items_path = 'item'
        file_base = f"$_{output_prefix}"
    else:
        items_path = array_key + '.item'
        file_base = f"{array_key}_{output_prefix}"

    file_count = 0
    current_chunk = []
    total_items = 0
    
    log(f"Разбиение массива '{array_key}' (порциями по {items_per_file})...")

    with open(input_file, 'rb') as f:
        items = ijson.items(f, items_path)
        for item in items:
            current_chunk.append(item)
            total_items += 1

            if len(current_chunk) >= items_per_file:
                out_obj = copy.deepcopy(base_other_data)
                if array_key == '$':
                    out_obj = current_chunk
                else:
                    out_obj[array_key] = current_chunk
                _write_part(out_obj, file_count, file_base)
                file_count += 1
                current_chunk = []
                # Вывод прогресса каждые 10 файлов или 10000 элементов
                if file_count % 10 == 0:
                    log(f"  ... создано файлов: {file_count}, обработано элементов: {total_items}")

        if current_chunk:
            out_obj = copy.deepcopy(base_other_data)
            if array_key == '$':
                out_obj = current_chunk
            else:
                out_obj[array_key] = current_chunk
            _write_part(out_obj, file_count, file_base)
            file_count += 1

    if total_items == 0:
        if not QUIET:
            log(f"Предупреждение: массив '{array_key}' пуст, файлы не созданы.", force=True)
    else:
        if not QUIET:
            result(f"Массив '{array_key}' разбит на {file_count} файлов (всего элементов: {total_items}).")

# ----------------------------------------------------------------------
# Точка входа
# ----------------------------------------------------------------------

def main():
    global VERBOSE, QUIET

    parser = argparse.ArgumentParser(
        description="Инструмент для разделения JSON-файлов с массивами верхнего уровня."
    )
    parser.add_argument("input_file", help="Путь к исходному JSON-файлу")

    # Группа взаимоисключающих команд
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--structure", "-t", action="store_true",
                       help="Показать структуру JSON и выйти")
    group.add_argument("--stats", "-s", action="store_true",
                       help="Подсчитать количество элементов во всех массивах")
    group.add_argument("--split", "-d", action="store_true",
                       help="Выполнить разбиение всех массивов (каждый в свою серию файлов)")

    # Опции для --split и --stats
    parser.add_argument("--array", "-a", dest="array_key",
                        help="Путь к конкретному массиву верхнего уровня (например, items или $ для корневого). "
                             "Если не указан, обрабатываются все массивы верхнего уровня.")
    parser.add_argument("--items", "-n", type=int, default=1000,
                        help="Количество элементов в одном выходном файле (по умолчанию 1000)")
    parser.add_argument("--prefix", "-p", default="part",
                        help="Префикс имён выходных файлов (по умолчанию 'part'). "
                             "Файлы будут иметь вид 'имя_префикс_XXXX.json'")
    parser.add_argument("--verbose", "-v", action="store_true",
                        help="Включить подробный вывод хода выполнения программы")
    parser.add_argument("--quiet", "-q", action="store_true",
                        help="Тихий режим: отключить весь вывод")

    args = parser.parse_args()

    # Установка режимов (по умолчанию обычный режим с минимальным выводом)
    if args.verbose:
        VERBOSE = True
    elif args.quiet:
        QUIET = True

    # Проверка наличия файла
    if not os.path.exists(args.input_file):
        log(f"Ошибка: файл '{args.input_file}' не найден.", force=True)
        sys.exit(1)

    # Вывод сообщения о начале анализа (для всех команд)
    if args.split:
        if not QUIET:
            result(f"Анализ структуры файла '{args.input_file}'...")
    elif args.stats:
        result(f"Анализ структуры файла '{args.input_file}'...")
    elif args.structure:
        result(f"Анализ структуры файла '{args.input_file}'...")

    # Команда --structure
    if args.structure:
        show_json_structure(args.input_file)
        return

    # Получаем список всех массивов верхнего уровня
    try:
        arrays = find_top_level_arrays(args.input_file)
    except Exception as e:
        log(f"Ошибка при анализе файла: {e}", force=True)
        sys.exit(1)

    # Сохраняем все найденные массивы для использования в --split
    all_arrays = arrays.copy()

    # Если указан конкретный массив, фильтруем список для обработки
    if args.array_key:
        if args.array_key in arrays:
            arrays = [args.array_key]
        else:
            log(f"Ошибка: массив '{args.array_key}' не найден в файле.", force=True)
            sys.exit(1)

    # Команда --stats
    if args.stats:
        if not arrays:
            log("В файле не найдено массивов верхнего уровня.", force=True)
            return

        # Сортируем массивы по имени ($ всегда первый)
        def sort_key(name):
            return (0 if name == '$' else 1, name)

        arrays.sort(key=sort_key)

        result("Статистика по массивам верхнего уровня:")
        for name in arrays:
            # В verbose режиме показываем процесс подсчёта
            show_progress = VERBOSE
            total = count_array_items(args.input_file, name, show_progress=show_progress)
            if name == '$':
                result(f"  $ (корневой массив): {total} элементов")
            else:
                result(f"  {name}: {total} элементов")
        return

    # Команда --split
    if args.split:
        if not arrays:
            log("Ошибка: в файле не найдено массивов верхнего уровня.", force=True)
            sys.exit(1)

        # Если указан конкретный массив, исключаем ВСЕ массивы из base_other
        # Если не указан, исключаем только обрабатываемые массивы
        arrays_to_exclude = all_arrays if args.array_key else arrays

        # Если есть корневой массив, он обрабатывается отдельно, для него не нужно исключать ключи
        regular_arrays = [a for a in arrays if a != '$']
        root_array_exists = '$' in arrays

        # Строим базовый объект, исключая все массивы (или все, если указан --array)
        if regular_arrays:
            try:
                base_other = build_other_data_excluding_arrays(args.input_file, arrays_to_exclude)
            except RuntimeError as e:
                log(f"Ошибка при анализе структуры: {e}", force=True)
                sys.exit(1)
        else:
            base_other = {}

        # Разбиваем каждый обычный массив
        for arr in regular_arrays:
            split_single_array(args.input_file, arr, base_other,
                               args.items, args.prefix)

        # Если есть корневой массив, разбиваем его (используем пустую основу)
        if root_array_exists:
            split_single_array(args.input_file, '$', {},
                               args.items, args.prefix)

if __name__ == '__main__':
    main()