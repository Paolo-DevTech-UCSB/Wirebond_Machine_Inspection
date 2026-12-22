"""Read the module reports back and print the overview table."""
import logging
import os

from Folder_to_Report_config import CLASS_NAMES, REPORT_NAME, REPORT_ROOT, list_dirs

log = logging.getLogger("wirebond")

COLUMNS = [
    ("module name", "module"),
    ("images", "Total images"),
    ("detections", "Total detections"),
    ("3-bond", "three_bonds"),
    ("debris", "debris"),
    ("disfigured", "disfigured_bond"),
    ("missing", "missing_bond"),
    ("tape", "tape_in_hole"),
    ("skipped", "Skipped images"),
    ("flags", "flags"),
]
COUNT_KEYS = {"Total images", "Total detections", "Skipped images", *CLASS_NAMES.values()}


def get_all_report_file_paths():
    paths = (os.path.join(REPORT_ROOT, d, REPORT_NAME) for d in list_dirs(REPORT_ROOT))
    return [p for p in paths if os.path.isfile(p)]


def parse_module_report(path):
    stats = dict.fromkeys(COUNT_KEYS, 0)
    stats["module"] = os.path.basename(os.path.dirname(path))
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            key, _, value = line.strip().partition(":")
            if key in COUNT_KEYS and value.strip().isdigit():
                stats[key] = int(value)

    flags = [short for key, short in (("debris", "debris"), ("missing_bond", "missing"),
                                      ("disfigured_bond", "disfigured"), ("tape_in_hole", "tape"),
                                      ("Skipped images", "skipped")) if stats[key]]
    stats["flags"] = ", ".join(flags) or "OK"
    return stats


def Main():
    rows = []
    for path in get_all_report_file_paths():
        try:
            rows.append(parse_module_report(path))
        except OSError as e:
            log.error("Could not read %s: %s", path, e)

    header = " | ".join(f"{title:<{18 if i == 0 else 10}}" for i, (title, _) in enumerate(COLUMNS))
    print("\n" + header + "\n" + "-" * len(header))
    for row in rows:
        print(" | ".join(f"{row[key]!s:<{18 if i == 0 else 10}}" for i, (_, key) in enumerate(COLUMNS)))
