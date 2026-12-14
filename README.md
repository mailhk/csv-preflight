# CSV Preflight

Check a CSV before importing it into a spreadsheet or database. Find uneven rows, ambiguous headers and identifiers that might lose digits. Reports show locations and counts without printing cell values or header names.

**Python 3.9+ · Standard library only · Runs offline · Read-only**

[中文使用说明](#中文使用说明) · [Example file](example.csv) · [MIT license](LICENSE)

## Try it

Download [csv_preflight.py](csv_preflight.py) and [example.csv](example.csv) into the same folder, then run:

```sh
python3 csv_preflight.py example.csv
```

The example intentionally has two risky identifiers and a missing field. The command exits with status 1.

```text
utf-8 | comma | 3 columns | 3 records
line 2, column 1 [leading_zero] Import as text to preserve leading zeros.
line 3, column 1 [long_integer] Import as text to preserve all digits.
line 4 [width_mismatch] Row width differs from the header. Expected 3, found 2.
1 error(s), 2 warning(s)
```

To fix this example, add a trailing comma to line 4 for the missing note. When importing the file, set the first column to **Text** so the spreadsheet preserves the order IDs.

## Usage

```sh
# Legacy Chinese exports
python3 csv_preflight.py orders.csv --encoding big5
python3 csv_preflight.py catalog.tsv --encoding gb18030 --delimiter tab

# Read bytes from stdin and write machine-readable diagnostics
python3 csv_preflight.py - --json < example.csv

# Check an import in CI, failing on warnings too
python3 csv_preflight.py orders.csv --fail-on-warning --max-issues 5
```

On Windows, use `py -3` in place of `python3`.

| Option | Behavior |
| --- | --- |
| `--encoding auto` | Read UTF-8 by default. Recognize UTF-8, UTF-16 and UTF-32 byte order marks. Pass a Python text encoding explicitly for other exports. |
| `--delimiter auto` | Compare comma, tab, semicolon and pipe on a sample of up to 25 nonblank records from roughly the first 32 KiB of text. Default to comma if inconclusive. Override with `comma`, `tab`, `semicolon` or `pipe`. |
| `--json` | Include the chosen encoding, delimiter character, column and record totals, error and warning totals, counts by code and a list of findings. |
| `--max-issues N` | Keep the first N findings (default 20). Use 0 for totals only. The limit does not affect the exit status. |
| `--fail-on-warning` | Return 1 even if the only findings are warnings. |

Exit codes are **0** for a completed check with no blocking findings, **1** for data errors or promoted warnings, and **2** for usage, file or decoding errors. For status 2, look at stderr instead of parsing stdout as JSON.

## Reading the results

The first nonblank record is the header. Line and column numbers start at 1. A quoted record spanning several physical lines is reported at its starting line. The record count excludes the header and blank lines, and includes rows with a width mismatch.

| Severity | Code | Meaning |
| --- | --- | --- |
| Error | `empty_file` | No header was found. |
| Error | `empty_header` | A column name is empty after trimming whitespace. |
| Error | `duplicate_header` | Names match after trimming whitespace and Unicode case folding. |
| Error | `width_mismatch` | The number of fields differs from the header. |
| Error | `malformed_csv` | Python's strict CSV reader stopped, for example on an unclosed quote or a field exceeding its size limit. Counts cover the parsed portion only. |
| Warning | `blank_record` | A completely blank line outside a quoted field was skipped. |
| Warning | `leading_zero` | A string of two or more ASCII digits starts with zero. |
| Warning | `long_integer` | A string of 16 or more ASCII digits may lose precision. |

Detection is heuristic. Check the reported delimiter when the file has only a few rows or mixed punctuation. A successful check cannot verify business rules, detect every encoding mismatch or guarantee a particular spreadsheet's import behavior. The tool never rewrites the input.

## 中文使用说明

把 `csv_preflight.py` 和 `example.csv` 放在同一目录，打开终端运行：

```sh
python3 csv_preflight.py example.csv
```

示例中，第 2 行的订单号以零开头，第 3 行的订单号有 16 位。导入表格时，请将第一列设为文本，避免丢失前导零或末尾数字。第 4 行缺少备注字段，可在行尾补一个英文逗号，表示备注为空。

- 默认按 UTF-8 读取，也能识别带 BOM 的 UTF-16、UTF-32。繁体中文旧文件可尝试 `--encoding big5` 或 `--encoding big5hkscs`，简体中文旧文件可尝试 `--encoding gb18030`。
- 自动识别的分隔符有误时，可用 `--delimiter tab` 指定制表符，或用 `--delimiter semicolon` 指定分号。
- 工具在本地只读检查文件。报告只标明问题类型、位置和统计信息，不输出表头名称或单元格内容。

## Development

Run `python3 -B -m unittest -v` from the repository root. Tests use synthetic inputs, including multilingual text and quoted line breaks. To report a bug, include the Python version, command, expected result and a small fictional CSV that reproduces it. Please keep private exports out of issues.
