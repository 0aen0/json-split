# JSON Split & Viewer — Context Guide

## Project Overview

This project contains **two Python utilities** for streaming analysis and splitting of large JSON files using the `ijson` library. The tools enable working with files of any size without loading them entirely into memory.

### Components

| File | Purpose |
|------|---------|
| `json-split.py` | Main utility for viewing structure, counting array elements, and splitting top-level arrays into chunks |

### Key Features

- **Streaming processing** via `ijson` — handles arbitrarily large files
- **Structure visualization** — displays key hierarchy with data types (array elements shown as `*`)
- **Array counting** — fast element count for all top-level arrays without full file load
- **JSON splitting** — divides top-level arrays into chunks while preserving root object fields
- **Targeted splitting** — use `--array` option to split a specific array only (other arrays excluded from output)
- **Output control** — `--verbose` for detailed progress, `--quiet` for silent operation
- **UTF-8 output** with `ensure_ascii=True` — all non-ASCII characters are escaped (`\uXXXX`)

## Requirements

- **Python 3.6+**
- **ijson** library: `pip install ijson` or `pip install -r requirements.txt`

## Building and Running

### View JSON Structure
```bash
python json-split.py <file.json> --structure
# or
python json-split.py <file.json> -t
```

### Count Array Elements
```bash
# Count all top-level arrays
python json-split.py <file.json> --stats

# Count specific array only
python json-split.py <file.json> --stats --array <path>
```

### Split JSON File
```bash
# Split all top-level arrays (default output mode)
python json-split.py <file.json> --split --items <N> --prefix <prefix>
# or with short option
python json-split.py <file.json> -d --items <N> --prefix <prefix>

# Split specific array only (other arrays excluded from output files)
python json-split.py <file.json> --split --array <path> --items <N> --prefix <prefix>

# Split with verbose output
python json-split.py <file.json> --split --items <N> --prefix <prefix> --verbose

# Split with quiet mode (no output)
python json-split.py <file.json> --split --items <N> --prefix <prefix> --quiet
```

## Commands Reference

| Command | Description | Requires |
|---------|-------------|----------|
| `--structure` / `-t` | Show JSON structure and exit | — |
| `--stats` / `-s` | Count elements in all top-level arrays | `--array` (optional, counts specific array if provided) |
| `--split` / `-d` | Split arrays into chunks | `--array` (optional, splits specific array if provided) |

## Options

| Option | Default | Description |
|--------|---------|-------------|
| `--array PATH` / `-a` | — | Path to specific top-level array: `items` or `$` for root array. If omitted, all top-level arrays are processed. |
| `--items N` / `-n` | `1000` | Number of elements per output file |
| `--prefix PREFIX` / `-p` | `part` | Prefix for output filenames (`{array}_{prefix}_XXXX.json`) |
| `--verbose` / `-v` | off | Enable detailed progress output |
| `--quiet` / `-q` | off | Quiet mode for `--split`: suppress all output |

## Output Modes for `--split`

| Mode | Command | Output |
|------|---------|--------|
| **quiet** | `--split -q` | (none — files created silently) |
| **default** | `--split` | "Анализ структуры файла..." + split results per array |
| **verbose** | `--split -v` | Full detailed output: analysis, progress, created files, summaries |

For `--stats` and `--structure`, output is always enabled.

## Supported JSON Structures

### Root Object with Arrays
```json
{
  "users": [...],      // Top-level array, can be split
  "products": [...],   // Top-level array, can be split
  "total": 1000        // Scalar, included in all output files
}
```

### Root Array
```json
[ ... ]  // Referenced as '$'
```

**Note:** Only **top-level arrays** are supported. Use `--array` to target a specific array.

## Output File Content

### Without `--array` (all arrays)
Each array is split into its own series of files:
- `users_part_0000.json` contains: `{"users": [...], "total": 1000}`
- `products_part_0000.json` contains: `{"products": [...], "total": 1000}`

### With `--array users` (specific array)
Only the specified array is included in output files:
- `users_part_0000.json` contains: `{"users": [...], "total": 1000}`
- Other arrays (e.g., `products`) are **excluded** from output

## Output File Naming

For `--split` mode:
- Format: `{array_name}_{prefix}_{NNNN}.json`
- Example: `users_part_0000.json`, `users_part_0001.json`
- For root array: `$_part_0000.json`

When splitting all arrays (without `--array`), each array gets its own series of files.

## Development Conventions

- **Streaming-first**: All operations use `ijson.parse()` or `ijson.items()` for memory efficiency
- **Error handling**: Validates file existence, JSON integrity, and array paths
- **Type encoding**: Custom `DecimalEncoder` handles `decimal.Decimal` types
- **UTF-8 with escaping**: Output files use `ensure_ascii=True` for maximum compatibility
- **Output control**: `log()` for verbose messages, `result()` for always-visible output
- **Array isolation**: With `--array`, only the specified array is included in output (others excluded)

## Common Workflows

### 1. Explore unknown JSON
```bash
python json-split.py data.json --structure
```

### 2. Check array sizes before splitting
```bash
python json-split.py data.json --stats
```

### 3. Split all arrays into manageable chunks
```bash
python json-split.py data.json --split --items 5000 --prefix chunk
```

### 4. Split specific array only (other arrays excluded)
```bash
python json-split.py data.json --split --array users --items 5000 --prefix chunk
```

### 5. Batch processing with quiet mode
```bash
python json-split.py data.json --split --items 5000 --prefix chunk --quiet
```

### 6. Debug with verbose output
```bash
python json-split.py data.json --split --items 5000 --prefix chunk --verbose
```

## Known Limitations

- Only **top-level arrays** can be split (arrays directly under root object)
- Nested arrays are not supported for splitting
- Non-ASCII characters are escaped in output (by design)
- Each array is split into separate files (not combined into single output)
