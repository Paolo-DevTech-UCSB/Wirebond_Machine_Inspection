"""Fill Images_To_Review with every possible defect and every notch image, and open its folders."""
import logging
import os
import shutil

from Folder_to_Report_config import (CLASS_NAMES, CONFIG, PROCESSED_ROOT, REPORT_NAME, REPORT_ROOT,
                                     list_files, review_dir)
import Text_Report
from Text_Report import get_all_report_file_paths

log = logging.getLogger("wirebond")

DEFECT_HEADERS = {f"{name}:" for name in CLASS_NAMES.values() if name != "three_bonds"}


def find_problem_images(report_path):
    images, in_defect_section = set(), False
    with open(report_path, encoding="utf-8", errors="replace") as f:
        for line in map(str.strip, f):
            if line.endswith(":"):
                in_defect_section = line in DEFECT_HEADERS
            elif in_defect_section and " [" in line:
                images.add(line.split(" [")[0])     # file names may contain spaces
    return images


def _copy_if_changed(src, dst):
    if os.path.exists(dst):
        a, b = os.stat(src), os.stat(dst)
        if a.st_size == b.st_size and abs(a.st_mtime - b.st_mtime) < 2:
            return 0
    shutil.copy2(src, dst)
    return 1


def collect_module(module):
    """Copy one module's review images. Returns how many were new."""
    copied = 0
    module_dir = os.path.join(REPORT_ROOT, module)
    report = os.path.join(module_dir, REPORT_NAME)
    try:
        # The model does not grade notch images, so a person has to look at all of them.
        notch_dir = os.path.join(PROCESSED_ROOT, module, "Notch")
        sources = [os.path.join(notch_dir, name) for name in list_files(notch_dir)
                   if name.lower().endswith(".png")]
        sources += [os.path.join(module_dir, name) for name in find_problem_images(report)]
        if sources:
            out_dir = review_dir(module)
            os.makedirs(out_dir, exist_ok=True)
            _copy_if_changed(report, os.path.join(out_dir, REPORT_NAME))
            for src in sources:
                if os.path.exists(src):
                    copied += _copy_if_changed(src, os.path.join(out_dir, os.path.basename(src)))
    except OSError as e:
        log.error("%s: could not copy review images: %s", module, e)
    return copied


def organize_images():
    copied = sum(collect_module(os.path.basename(os.path.dirname(report)))
                 for report in get_all_report_file_paths())
    if copied:      # images of newly graded modules were already collected one by one
        log.info("Missing review images added: %d", copied)


def find_module(answer, listed, modules):
    """The module meant by a row number, or by any part of a name that fits only one module."""
    if answer in map(str, range(1, len(listed) + 1)):      # "0002" is part of a name, not row 2
        return listed[int(answer) - 1]
    matches = [m for m in modules if answer.upper() in m.upper()]
    return matches[0] if len(matches) == 1 else None


def open_review_folders(listed, page_open=False):
    """Let the user open review folders by row number until they press Enter."""
    listed = list(listed)
    modules = [os.path.basename(os.path.dirname(p)) for p in get_all_report_file_paths()]
    print("\nOpen a review folder: type its row number (or part of any module name).\n"
          + ("Press Enter to finish. This also stops the browser page." if page_open else
             "Type m to show more modules. Press Enter to finish."))
    while True:
        try:
            answer = input("Open: ").strip()
        except EOFError:
            return
        if not answer:
            return
        if answer.lower() == "m":
            more = [r for r in Text_Report.load_rows() if r["module"] not in listed][:CONFIG["TABLE_ROWS"]]
            for number, row in enumerate(more, len(listed) + 1):
                row["number"] = number
            listed += [row["module"] for row in more]
            if more:
                Text_Report.print_rows(more)
            else:
                print("  All modules are already listed.")
            continue
        module = find_module(answer, listed, modules)
        if module is None:
            print("  No single module matches that.")
        elif not os.path.isdir(review_dir(module)):
            print(f"  {module} has no images to review.")
        else:
            print(f"  Opening {module}")
            try:
                os.startfile(review_dir(module))
            except OSError as e:
                print(f"  Could not open it: {e}")
