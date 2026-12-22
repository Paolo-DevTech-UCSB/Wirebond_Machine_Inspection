"""Copy every image with a possible defect into the Images_To_Review folder."""
import logging
import os
import shutil

from Folder_to_Report_config import CLASS_NAMES, REPORT_NAME, REPORT_ROOT, REVIEW_ROOT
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


def organize_images():
    copied = 0
    for report in get_all_report_file_paths():
        module_dir = os.path.dirname(report)
        module = os.path.basename(module_dir)
        try:
            images = find_problem_images(report)
            if not images:
                continue
            out_dir = os.path.join(REVIEW_ROOT, f"{module}_photos_need_review")
            os.makedirs(out_dir, exist_ok=True)
            _copy_if_changed(report, os.path.join(out_dir, REPORT_NAME))
            for name in images:
                src = os.path.join(module_dir, name)
                if os.path.exists(src):
                    copied += _copy_if_changed(src, os.path.join(out_dir, name))
        except OSError as e:
            log.error("%s: could not copy review images: %s", module, e)
    log.info("Images copied for review: %d", copied)
