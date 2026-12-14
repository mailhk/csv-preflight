"""Check CSV structure and flag identifiers at risk during spreadsheet import."""

import argparse
import codecs
import csv
import io
import itertools
import json
import sys
from collections import Counter

DELIMITERS = {"comma": ",", "tab": "\t", "semicolon": ";", "pipe": "|"}
ERRORS = {
    "empty_file": "No header found.",
    "empty_header": "Header is empty.",
    "duplicate_header": "Header repeats an earlier column name.",
    "width_mismatch": "Row width differs from the header.",
    "malformed_csv": "CSV parsing stopped. Check quoting and field size.",
}
WARNINGS = {
    "blank_record": "Blank line skipped.",
    "leading_zero": "Import as text to preserve leading zeros.",
    "long_integer": "Import as text to preserve all digits.",
}


def detect_encoding(stream):
    prefix = stream.peek(4)[:4]
    # Check longer signatures first. UTF-32 LE starts with the UTF-16 LE BOM.
    if prefix.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        return "utf-32"
    if prefix.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return "utf-16"
    if prefix.startswith(codecs.BOM_UTF8):
        return "utf-8-sig"
    return "utf-8"


def detect_delimiter(sample):
    """Prefer separators that yield the header width on more sample records."""
    best = (-1, 0)
    choice = ","
    for sep in DELIMITERS.values():
        reader = csv.reader(sample, delimiter=sep, strict=True)
        widths = []
        try:
            for row in reader:
                if row:
                    widths.append(len(row))
                if len(widths) == 25:
                    break
        except csv.Error:
            # A final record may straddle the sample boundary.
            pass
        if widths and widths[0] > 1:
            score = (widths.count(widths[0]), widths[0])
            if score > best:
                best, choice = score, sep
    return choice


def inspect_csv(text, encoding, delimiter, limit):
    if delimiter == "auto":
        sample = text.readlines(32768)
        sep = detect_delimiter(sample)
        text = itertools.chain(sample, text)
    else:
        sep = DELIMITERS[delimiter]

    reader = csv.reader(text, delimiter=sep, strict=True)
    counts = Counter()
    issues = []
    columns = records = 0

    def add(code, **details):
        counts[code] += 1
        if len(issues) < limit:
            severity = "error" if code in ERRORS else "warning"
            issues.append(dict(code=code, severity=severity, line=start, **details))

    while True:
        # csv.reader.line_num points to the last physical line consumed.
        start = reader.line_num + 1
        try:
            row = next(reader)
        except StopIteration:
            if not columns:
                add("empty_file")
            break
        except csv.Error:
            add("malformed_csv")
            break

        if not row:
            add("blank_record")
            continue
        if not columns:
            columns = len(row)
            seen = {}
            for index, name in enumerate(row, 1):
                key = name.strip().casefold()
                if not key:
                    add("empty_header", column=index)
                elif key in seen:
                    add("duplicate_header", column=index, first_column=seen[key])
                else:
                    seen[key] = index
            continue

        records += 1
        if len(row) != columns:
            add("width_mismatch", expected=columns, actual=len(row))
        for index, value in enumerate(row, 1):
            if value.isascii() and value.isdigit():
                if len(value) > 1 and value.startswith("0"):
                    add("leading_zero", column=index)
                if len(value) > 15:
                    add("long_integer", column=index)

    return {
        "encoding": encoding,
        "delimiter": sep,
        "columns": columns,
        "records": records,
        "errors": sum(counts[code] for code in ERRORS),
        "warnings": sum(counts[code] for code in WARNINGS),
        "counts": dict(counts),
        "issues": issues,
    }


def print_report(report):
    name = next(k for k, v in DELIMITERS.items() if v == report["delimiter"])
    print("{encoding} | {sep} | {columns} columns | {records} records".format(
        sep=name, **report))
    for issue in report["issues"]:
        position = "line {line}".format(**issue)
        if "column" in issue:
            position += ", column {column}".format(**issue)
        code = issue["code"]
        message = ERRORS.get(code) or WARNINGS[code]
        if code == "width_mismatch":
            message += " Expected {expected}, found {actual}.".format(**issue)
        if code == "duplicate_header":
            message += " First seen in column {first_column}.".format(**issue)
        print(f"{position} [{code}] {message}")
    hidden = sum(report["counts"].values()) - len(report["issues"])
    if hidden:
        print(f"... {hidden} more findings (use --max-issues to show more)")
    print("{errors} error(s), {warnings} warning(s)".format(**report))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", help="CSV file or - for standard input")
    parser.add_argument("--encoding", default="auto",
                        help="text codec, e.g. big5 or gb18030 (default: BOM or UTF-8)")
    parser.add_argument("--delimiter", default="auto", choices=["auto", *DELIMITERS])
    parser.add_argument("--max-issues", type=int, default=20, metavar="N",
                        help="show the first N findings; always count all (default: 20)")
    parser.add_argument("--fail-on-warning", action="store_true",
                        help="exit 1 for warnings as well as errors")
    parser.add_argument("--json", action="store_true", help="emit a JSON report")
    args = parser.parse_args()
    if args.max_issues < 0:
        parser.error("--max-issues must be non-negative")

    try:
        with (sys.stdin.buffer if args.file == "-" else open(args.file, "rb")) as source:
            encoding = detect_encoding(source) if args.encoding == "auto" else args.encoding
            # Keep a UTF-8 BOM out of the first header even with --encoding utf8.
            if codecs.lookup(encoding).name == "utf-8" and source.peek(3).startswith(codecs.BOM_UTF8):
                encoding = "utf-8-sig"
            with io.TextIOWrapper(source, encoding=encoding, newline="") as text:
                report = inspect_csv(text, encoding, args.delimiter, args.max_issues)
    except (UnicodeError, LookupError, ValueError):
        parser.error("cannot decode input; check --encoding (e.g. big5 or gb18030)")
    except OSError:
        parser.error("cannot read input; check the path and permissions")

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print_report(report)
    return int(report["errors"] > 0 or (args.fail_on_warning and report["warnings"] > 0))


if __name__ == "__main__":
    sys.exit(main())
