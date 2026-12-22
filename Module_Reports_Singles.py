"""Run the YOLO model on a module's crops and write its text report."""
import logging
import os
from collections import defaultdict
from functools import lru_cache

from Folder_to_Report_config import (CLASS_NAMES, CONFIG, PROCESSED_ROOT, REPORT_NAME,
                                     REPORT_ROOT, UNRECOGNIZED, list_files, move_into_place)
from Image_Preprocessor import (BadPhoto, classify_from_filename, is_usable, load_photo,
                                photos_to_crop)

log = logging.getLogger("wirebond")

THREE_BONDS = 4


@lru_cache(maxsize=1)
def get_model():
    """Load the model once, and only when there is something to grade."""
    path = CONFIG["MODEL_PATH"]
    if not os.path.isfile(path):
        raise FileNotFoundError(f"Model file not found: {path}")
    from ultralytics import YOLO
    return YOLO(path)


def report_path(module):
    return os.path.join(REPORT_ROOT, module, REPORT_NAME)


def graded_crops(module):
    """{path: stat} for every crop the model should look at."""
    crops = {}
    for folder in CONFIG["GRADED_FOLDERS"]:
        root = os.path.join(PROCESSED_ROOT, module, folder)
        for name, st in list_files(root).items():
            if name.lower().endswith((".png", ".jpg", ".jpeg")):
                crops[os.path.join(root, name)] = st
    return crops


def needs_grading(module):
    """True if there is no report yet, or a crop was made after the report."""
    crops = graded_crops(module)
    if not crops:
        return False
    if not os.path.isfile(report_path(module)):
        return True
    return max(st.st_mtime for st in crops.values()) > os.path.getmtime(report_path(module))


def plan_module(module):
    """(photos_to_crop, photos_to_grade) for this module; (0, 0) means nothing to do."""
    todo = photos_to_crop(module)
    if not needs_grading(module):
        if not todo:
            return 0, 0
        # A finished module is graded again only if one of the new photos is usable.
        if os.path.isfile(report_path(module)) and not any(is_usable(module, f) for f in todo):
            return len(todo), 0
    new = sum(classify_from_filename(f) in CONFIG["GRADED_FOLDERS"] for f in todo)
    return len(todo), len(graded_crops(module)) + new


def boxes_overlap(a, b):
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


def grade_image(model, path, out_dir):
    """Save the annotated image and return [(class_id, [x1, y1, x2, y2]), ...]."""
    load_photo(path, min_size=(1, 1))       # clear error for damaged crops
    result = model(path, verbose=False)[0]
    result.save(os.path.join(out_dir, os.path.basename(path)))
    return [(int(box.cls[0]), [round(v, 2) for v in box.xyxy[0].tolist()])
            for box in result.boxes]


def build_report(module, detections, skipped):
    counts = defaultdict(int)
    by_class = defaultdict(lambda: defaultdict(list))
    for img, found in detections.items():
        for cls_id, box in found:
            counts[cls_id] += 1
            by_class[cls_id][img].append(box)

    unrecognized = sum(reason == UNRECOGNIZED for reason in skipped.values())
    lines = [
        "MODULE REPORT",
        f"Module ID: {module}",
        f"Total images: {len(detections)}",
        f"Total detections: {sum(counts.values())}",
        f"Corrupted images: {len(skipped) - unrecognized}",
        f"Unrecognized images: {unrecognized}",
        "",
        "Class Counts:",
    ]
    lines += [f"  {name}: {counts[cls_id]}" for cls_id, name in CLASS_NAMES.items()]

    lines += ["", "Images with detections:"]
    for cls_id, name in CLASS_NAMES.items():
        lines += ["", f"{name}:"]
        lines += [f"  {img} " + " ".join(str(b) for b in boxes)
                  for img, boxes in by_class[cls_id].items()] or ["  (none)"]

    lines += ["", "Images with THREE_BONDS overlaps:"]
    any_overlap = False
    for img, found in detections.items():
        overlaps = [f"  three_bonds {tb} overlaps with {CLASS_NAMES[c]} {box}"
                    for t, tb in found if t == THREE_BONDS
                    for c, box in found if c != THREE_BONDS and boxes_overlap(tb, box)]
        if overlaps:
            any_overlap = True
            lines += ["", f"{img}:"] + overlaps
    if not any_overlap:
        lines.append("  (none)")

    lines += ["", "Images not graded:"]
    lines += [f"  {img} - {reason}" for img, reason in sorted(skipped.items())] or ["  (none)"]
    return "\n".join(lines) + "\n"


def evaluate_module(module, skipped=None, on_photo=lambda: None):
    """Grade one module. `skipped` holds photos that already failed preprocessing.

    Returns every skipped photo. The report is written last, so an interrupted
    module has no report and is simply graded again on the next run.
    """
    skipped = dict(skipped or {})
    for name in list_files(os.path.join(PROCESSED_ROOT, module, "Unprocessed")):
        if name.lower().endswith(".png"):
            skipped[name] = UNRECOGNIZED
    model = get_model()
    out_dir = os.path.join(REPORT_ROOT, module)
    os.makedirs(out_dir, exist_ok=True)

    detections = {}
    for path in sorted(graded_crops(module)):
        name = os.path.basename(path)
        try:
            detections[name] = grade_image(model, path, out_dir)
        except BadPhoto as e:
            skipped[name] = str(e)
        except Exception as e:
            log.exception("%s: could not grade %s", module, name)
            skipped[name] = f"{type(e).__name__}: {e}"
        finally:
            on_photo()

    if not detections:
        raise RuntimeError("none of its images could be graded, so no report was written")

    path = report_path(module)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        f.write(build_report(module, detections, skipped))
    move_into_place(path + ".tmp", path)
    return skipped
