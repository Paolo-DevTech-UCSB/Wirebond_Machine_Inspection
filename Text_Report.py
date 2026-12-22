"""Read the module reports back and print the overview table."""
import logging
import os
import re
import sys
import time
from pathlib import Path

from Folder_to_Report_config import (CLASS_NAMES, CONFIG, REPORT_NAME, REPORT_ROOT, UNRECOGNIZED,
                                     list_dirs, review_dir)

# Section listing the photos that were not graded; reports before 22 Dec 2026 use the second title.
NOT_GRADED_HEADERS = ("Images not graded:", "Skipped images (not graded):")

log = logging.getLogger("wirebond")

COLUMNS = [
    ("#", "number"),
    ("module name", "module"),
    ("graded", "graded"),
    ("images", "Total images"),
    ("detections", "Total detections"),
    ("3-bond", "three_bonds"),
    ("other", "other"),
    ("debris", "debris"),
    ("disfigured", "disfigured_bond"),
    ("missing", "missing_bond"),
    ("tape", "tape_in_hole"),
    ("corrupted", "corrupted"),
    ("unrecognized", "unrecognized"),
    ("flags", "flags"),
]
COUNT_KEYS = {"Total images", "Total detections", *CLASS_NAMES.values()}


def get_all_report_file_paths():
    paths = (os.path.join(REPORT_ROOT, d, REPORT_NAME) for d in list_dirs(REPORT_ROOT))
    return [p for p in paths if os.path.isfile(p)]


def parse_module_report(path):
    stats = dict.fromkeys([*COUNT_KEYS, "corrupted", "unrecognized"], 0)
    stats["module"] = os.path.basename(os.path.dirname(path))
    with open(path, encoding="utf-8", errors="replace") as f:
        not_graded = False
        for line in map(str.strip, f):
            if line in NOT_GRADED_HEADERS:
                not_graded = True
            elif not_graded and " - " in line:
                stats["unrecognized" if line.endswith(UNRECOGNIZED) else "corrupted"] += 1
            key, _, value = line.partition(":")
            if key in COUNT_KEYS and value.strip().isdigit():
                stats[key] = int(value)

    flags = [short for key, short in (("debris", "debris"), ("missing_bond", "missing"),
                                      ("disfigured_bond", "disfigured"), ("tape_in_hole", "tape"),
                                      ("corrupted", "corrupted"),
                                      ("unrecognized", "unrecognized")) if stats[key]]
    stats["flags"] = ", ".join(flags) or "OK"
    stats["other"] = stats["Total detections"] - stats["three_bonds"]
    stats["mtime"] = os.path.getmtime(path)
    stats["graded"] = time.strftime("%b %d %H:%M", time.localtime(stats["mtime"]))
    return stats


RED, GREEN, RESET = "\033[91m", "\033[92m", "\033[0m"


def row_color(row):
    """Red: many detections besides three_bonds. Green: none, and every photo was graded."""
    if row["other"] * 100 >= CONFIG["RED_PER_100_IMAGES"] * max(row["Total images"], 1):
        return RED
    if row["other"] == row["corrupted"] == row["unrecognized"] == 0:
        return GREEN
    return ""


# One colour per tag, kept away from the red and green used for whole rows.
TAG_COLORS = {
    "debris": "\033[38;5;227m",       # yellow
    "missing": "\033[38;5;201m",      # magenta
    "disfigured": "\033[38;5;51m",    # cyan
    "tape": "\033[38;5;208m",         # orange
    "corrupted": "\033[38;5;105m",    # violet
    "unrecognized": "\033[38;5;39m",  # blue
}
DIM = "\033[90m"
BRIGHT_GREEN = "\033[1;38;5;46m"


WIDTHS = [3, 16, 12] + [max(len(title), 4) for title, _ in COLUMNS[3:]]


def format_row(values):
    return " | ".join(f"{v!s:<{w}}" for v, w in zip(values, WIDTHS)).rstrip()


def color_tags(text, base=""):
    """Colour every tag word in text, returning to the base colour after each one."""
    return re.sub("|".join(TAG_COLORS), lambda m: TAG_COLORS[m[0]] + m[0] + RESET + base, text)


LEGEND = [
    ("images", "photos the model graded"),
    ("detections", "everything the model found (3-bond + other)"),
    ("3-bond", "normal bonds"),
    ("other", "possible problems, the total of the next four columns"),
    ("debris", "dust, particles or other foreign material"),
    ("disfigured", "wire is there but the bond is bent, twisted or collapsed"),
    ("missing", "no wire on the pad"),
    ("tape", "tape in the hole"),
    ("corrupted", "damaged photo files, retake these"),
    ("unrecognized", "photo is fine, but its name or centre was not recognised, so it was not graded"),
]


def print_legend(use_color):
    print("\nWHAT THE COLUMNS MEAN")
    for title, meaning in LEGEND:
        cell = f"{title:<13}"
        print("  " + (color_tags(cell) if use_color else cell) + meaning)
    red, green, reset = (RED, GREEN, RESET) if use_color else ("", "", "")
    print(f"  {red}Red row{reset}      {CONFIG['RED_PER_100_IMAGES']} or more 'other' per 100 images")
    print(f"  {green}Green row{reset}    only normal bonds, and every photo was graded")
    if links_work():
        text = ">>> Ctrl+click an underlined module name to open its photos to review <<<"
        print(f"\n{BRIGHT_GREEN}{text}{RESET}" if use_color else f"\n{text}")


def links_work():
    """Windows Terminal can show links; the classic console cannot."""
    return bool(os.environ.get("WT_SESSION"))


def link(path, text):
    return f"\033]8;;{Path(path).as_uri()}\033\\\033[4m{text}\033[24m\033]8;;\033\\"


def link_to_review(module, text):
    folder = review_dir(module)
    if not links_work() or not os.path.isdir(folder):
        return text
    name = text.rstrip()
    return link(folder, name) + text[len(name):]


def format_color_row(row):
    """The row in its own colour, with each tag's count and flag in the tag's colour."""
    base = row_color(row)
    cells = []
    for (title, key), width in zip(COLUMNS, WIDTHS):
        cell = f"{row[key]!s:<{width}}"
        if title in TAG_COLORS:
            cell = (TAG_COLORS[title] if row[key] else DIM) + cell + RESET + base
        elif key == "module":
            cell = link_to_review(row["module"], cell)
        elif title == "flags":
            cell = color_tags(cell.rstrip(), base)
        cells.append(cell)
    return base + " | ".join(cells) + RESET


_parsed = {}     # {path: (time changed, stats)}, so unchanged reports are read only once


def load_rows():
    """Every report, newest first and numbered from 1."""
    rows = []
    for path in get_all_report_file_paths():
        try:
            changed = os.stat(path).st_mtime_ns
            if _parsed.get(path, (None,))[0] != changed:
                _parsed[path] = (changed, parse_module_report(path))
            rows.append(dict(_parsed[path][1]))
        except OSError as e:
            log.error("Could not read %s: %s", path, e)
    rows.sort(key=lambda r: (r["mtime"], r["module"]), reverse=True)
    for number, row in enumerate(rows, 1):
        row["number"] = number
    return rows


def print_rows(rows):
    use_color = sys.stdout.isatty()
    header = format_row([title for title, _ in COLUMNS])
    print("\n" + (color_tags(header) if use_color else header) + "\n" + "-" * (len(header) + 12))
    for row in rows:
        print(format_color_row(row) if use_color else format_row([row[key] for _, key in COLUMNS]))


def Main():
    """Print the newest modules and return the names listed, in row order."""
    rows = load_rows()
    oldest = time.time() - CONFIG["TABLE_DAYS"] * 24 * 3600
    shown = [r for r in rows if r["mtime"] >= oldest][:CONFIG["TABLE_ROWS"]]

    use_color = sys.stdout.isatty()
    if use_color:
        os.system("")       # switches on colour support in the Windows console
    print_legend(use_color)
    print_rows(shown)
    print(f"\nNewest first. Showing {len(shown)} of {len(rows)} modules.")
    return [row["module"] for row in shown]
