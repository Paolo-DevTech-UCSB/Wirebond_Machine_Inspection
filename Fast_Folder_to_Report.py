"""Wirebond pipeline: copy photos -> crop -> grade -> report -> collect images to review.

Each module is finished before the next one starts, and one bad photo or module
never stops the rest. It is safe to close the window: the next run carries on.
"""
import logging
import os
import sys
import time
from logging.handlers import RotatingFileHandler

import analyzing_ML_photos
import Text_Report
from copying_photo_folders import sync_photo_folders
from Folder_to_Report_config import CONFIG, INPUT_ROOT, PROCESSED_ROOT, REPORT_ROOT, list_dirs
from Image_Preprocessor import preprocess_module
from Module_Reports_Singles import evaluate_module, get_model, needs_grading

log = logging.getLogger("wirebond")


def setup_logging():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")    # odd characters must not crash a print
    file_handler = RotatingFileHandler(os.path.join(CONFIG["BASE_DIR"], "pipeline.log"),
                                       maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(logging.Formatter("%(message)s"))
    log.setLevel(logging.INFO)
    log.handlers[:] = [file_handler, console]
    log.propagate = False


def run_step(name, step):
    """Run a step that the rest of the pipeline can live without."""
    try:
        step()
    except Exception:
        log.exception("%s failed, carrying on", name)


def process_modules():
    """Returns ({module: {photo: reason}}, {module: error})."""
    bad_photos, failed = {}, {}
    modules = sorted(set(list_dirs(INPUT_ROOT)) | set(list_dirs(PROCESSED_ROOT)))
    for module in modules:
        start = time.time()
        try:
            made, skipped = preprocess_module(module)
            if skipped:
                bad_photos[module] = skipped
            if needs_grading(module):
                log.info("%s: %d new crops, grading...", module, made)
                get_model_or_exit()
                skipped = evaluate_module(module, skipped)
                if skipped:
                    bad_photos[module] = skipped
                log.info("%s: done in %.0f s", module, time.time() - start)
        except Exception as e:
            log.exception("%s: failed, moving on to the next module", module)
            failed[module] = f"{type(e).__name__}: {e}"
    return bad_photos, failed


def get_model_or_exit():
    """Without a model every module would fail the same way, so stop with one clear message."""
    try:
        get_model()
    except Exception as e:
        log.exception("The model could not be loaded")
        raise SystemExit(f"Stopping: the model could not be loaded ({e})")


def print_problems(bad_photos, failed):
    if bad_photos:
        log.warning("\nPHOTOS THAT COULD NOT BE USED (retake or re-send them):")
        for module, photos in bad_photos.items():
            for name, reason in sorted(photos.items()):
                log.warning("  %s / %s - %s", module, name, reason)
    if failed:
        log.error("\nMODULES THAT FAILED (they are tried again next run):")
        for module, reason in failed.items():
            log.error("  %s - %s", module, reason)
    if not bad_photos and not failed:
        log.info("\nNo problems.")


def main():
    for folder in (INPUT_ROOT, PROCESSED_ROOT, REPORT_ROOT):
        os.makedirs(folder, exist_ok=True)
    setup_logging()

    run_step("Copying photos from the Pi folder", sync_photo_folders)
    bad_photos, failed = process_modules()
    run_step("Report table", Text_Report.Main)
    run_step("Collecting images to review", analyzing_ML_photos.organize_images)
    print_problems(bad_photos, failed)
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nStopped. Run Start.bat again to carry on where it left off.")
        sys.exit(130)
