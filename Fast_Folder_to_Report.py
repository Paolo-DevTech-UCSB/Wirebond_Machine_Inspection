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
from Dashboard import Dashboard
from copying_photo_folders import sync_photo_folders
from Folder_to_Report_config import CONFIG, INPUT_ROOT, PROCESSED_ROOT, REPORT_ROOT, UNRECOGNIZED, list_dirs
from Image_Preprocessor import preprocess_module
from Module_Reports_Singles import evaluate_module, get_model, needs_grading, plan_module
from Progress import SECONDS_MODEL_LOAD, ConsoleHandler, Progress, clock_after, format_time

log = logging.getLogger("wirebond")


def setup_logging():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")    # odd characters must not crash a print
    file_handler = RotatingFileHandler(os.path.join(CONFIG["BASE_DIR"], "pipeline.log"),
                                       maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    console = ConsoleHandler(sys.stdout)
    console.setFormatter(logging.Formatter("%(message)s"))
    log.setLevel(logging.INFO)
    log.handlers[:] = [file_handler, console]
    log.propagate = False


def run_step(name, step):
    """Run a step that the rest of the pipeline can live without."""
    try:
        return step()
    except Exception:
        log.exception("%s failed, carrying on", name)


def plan_work():
    """Look at every module once. Returns ({module: (to_crop, to_grade)}, {module: error})."""
    work, failed = {}, {}
    for module in sorted(set(list_dirs(INPUT_ROOT)) | set(list_dirs(PROCESSED_ROOT))):
        try:
            to_crop, to_grade = plan_module(module)
            if to_crop or to_grade:
                work[module] = (to_crop, to_grade)
        except Exception as e:
            log.exception("%s: could not be checked", module)
            failed[module] = f"{type(e).__name__}: {e}"
    return work, failed


def process_modules(dashboard):
    """Returns ({module: {photo: reason}}, {module: error}, number of modules graded)."""
    dashboard.status = "Checking which modules need work..."
    log.info(dashboard.status)
    work, failed = plan_work()
    bad_photos, graded = {}, 0
    progress = Progress(work)
    to_grade = {m: grade for m, (_, grade) in work.items() if grade}
    if to_grade:
        estimate = progress.eta() + SECONDS_MODEL_LOAD
        log.info("\nModules to grade: %d. Photos: %d to crop, %d to grade", len(to_grade),
                 sum(crop for crop, _ in work.values()), sum(to_grade.values()))
        log.info("Estimated time: about %s (done around %s)\n",
                 format_time(estimate), clock_after(estimate))
        dashboard.status = f"{len(to_grade)} modules to grade, about {format_time(estimate)}. Loading the model..."
        log.info("Loading the model...")
        get_model_or_exit()
    else:
        log.info("Nothing new to grade.")

    console = next((h for h in log.handlers if isinstance(h, ConsoleHandler)), None)
    if console:
        console.progress = progress
    progress.start()
    if work:
        dashboard.progress = progress
    try:
        for module in work:
            start = time.time()
            progress.begin_module(module)
            try:
                made, skipped = preprocess_module(module, progress.cropped)
                if skipped:
                    bad_photos[module] = skipped
                if needs_grading(module):
                    skipped = evaluate_module(module, skipped, progress.graded)
                    graded += 1
                    analyzing_ML_photos.collect_module(module)
                    if skipped:
                        bad_photos[module] = skipped
                    log.info("%s: %d new crops, done in %s", module, made,
                             format_time(time.time() - start))
            except Exception as e:
                log.exception("%s: failed, moving on to the next module", module)
                failed[module] = f"{type(e).__name__}: {e}"
            progress.end_module()
            dashboard.refresh(bad_photos, failed)
    finally:
        dashboard.progress = None
        progress.clear()
        if console:
            console.progress = None
    if to_grade:
        log.info("Grading finished in %s", format_time(time.time() - progress.started))
    return bad_photos, failed, graded


def get_model_or_exit():
    """Without a model every module would fail the same way, so stop with one clear message."""
    try:
        get_model()
    except Exception as e:
        log.exception("The model could not be loaded")
        raise SystemExit(f"Stopping: the model could not be loaded ({e})")


def print_problems(bad_photos, failed):
    photos = [(module, name, reason) for module, found in bad_photos.items()
              for name, reason in sorted(found.items())]
    corrupted = [p for p in photos if p[2] != UNRECOGNIZED]
    unrecognized = [p for p in photos if p[2] == UNRECOGNIZED]
    if corrupted:
        log.warning("\nCORRUPTED PHOTOS (retake or re-send them):")
        for photo in corrupted:
            log.warning("  %s / %s - %s", *photo)
    if unrecognized:
        log.warning("\nUNRECOGNIZED PHOTOS (not damaged, but not graded; they are in the Unprocessed folder):")
        for module, name, _ in unrecognized:
            log.warning("  %s / %s", module, name)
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

    dashboard = Dashboard()
    interactive = sys.stdin.isatty() and sys.stdout.isatty()    # False when nobody is watching
    url = run_step("Dashboard page", dashboard.start) if interactive else None
    if url:
        log.info("The results are shown in your browser: %s\nKeep this window open while you use the page.\n", url)
        listed = [row["module"] for row in dashboard.rows]
    else:
        listed = run_step("Report table", Text_Report.Main)

    dashboard.status = "Copying new photos from the Pi folder..."
    run_step("Copying photos from the Pi folder", sync_photo_folders)
    bad_photos, failed, graded = process_modules(dashboard)
    dashboard.status = "Collecting images to review..."
    run_step("Collecting images to review", analyzing_ML_photos.organize_images)
    if url:
        run_step("Dashboard refresh", lambda: dashboard.refresh(bad_photos, failed))
        listed = [row["module"] for row in dashboard.rows]
    elif graded:
        listed = run_step("Report table", Text_Report.Main)
    dashboard.status = f"Finished. Modules graded in this run: {graded}"
    print_problems(bad_photos, failed)
    if listed and interactive:
        analyzing_ML_photos.open_review_folders(listed, page_open=bool(url))
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nStopped. Run Start.bat again to carry on where it left off.")
        sys.exit(130)
