"""Copy new module folders from the Pi drop folder into the pipeline input folder."""
import logging
import os
import shutil

from Folder_to_Report_config import CONFIG, INPUT_ROOT, list_dirs, list_files, move_into_place
from Image_Preprocessor import existing_crops, crop_name

log = logging.getLogger("wirebond")

SOURCE_DIR = CONFIG["PI_PHOTOS_DIR"]
HISTORY_FILE = os.path.join(CONFIG["BASE_DIR"], "photos_list.txt")
PARTIAL_DIR = os.path.join(CONFIG["BASE_DIR"], "_partial_copy")


def _copy_file(src, dst):
    """Copy through a temporary name, so an interrupted copy never looks finished."""
    tmp = dst + ".tmp"
    shutil.copy2(src, tmp)
    move_into_place(tmp, dst)


def _copy_new_folder(folder):
    # Built outside the input folder, then renamed into place in one step.
    partial = os.path.join(PARTIAL_DIR, folder)
    shutil.rmtree(partial, ignore_errors=True)
    shutil.copytree(os.path.join(SOURCE_DIR, folder), partial)
    move_into_place(partial, os.path.join(INPUT_ROOT, folder))


def _repair_folder(folder):
    """Fetch photos that arrived late or were cut off by an interrupted copy.

    A photo that has already been cropped is never replaced.
    """
    source = list_files(os.path.join(SOURCE_DIR, folder))
    have = list_files(os.path.join(INPUT_ROOT, folder))
    differs = [f for f, st in source.items()
               if f.lower().endswith(".png")
               and (f not in have or have[f].st_size != st.st_size)]
    if not differs:
        return 0
    crops = existing_crops(folder)
    wanted = [f for f in differs if crop_name(folder, f) not in crops]
    for name in wanted:
        _copy_file(os.path.join(SOURCE_DIR, folder, name),
                   os.path.join(INPUT_ROOT, folder, name))
    kept = len(differs) - len(wanted)
    if kept:
        log.info("%s: %d photos on the Pi differ from the ones already processed; kept the originals",
                 folder, kept)
    return len(wanted)


def sync_photo_folders():
    if not os.path.isdir(SOURCE_DIR):
        log.warning("Pi photo folder not found, skipping the copy step: %s", SOURCE_DIR)
        return
    os.makedirs(INPUT_ROOT, exist_ok=True)

    seen = set()
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, encoding="utf-8", errors="replace") as f:
            seen = {line.strip() for line in f if line.strip()}

    added = []
    for folder in list_dirs(SOURCE_DIR):
        try:
            if os.path.isdir(os.path.join(INPUT_ROOT, folder)):
                fetched = _repair_folder(folder)
                if fetched:
                    log.info("%s: fetched %d late or incomplete photos", folder, fetched)
            elif folder in seen:
                continue        # copied before, then removed from the input folder on purpose
            else:
                _copy_new_folder(folder)
                added.append(folder)
            if folder not in seen:
                with open(HISTORY_FILE, "a", encoding="utf-8") as f:
                    f.write(folder + "\n")
        except OSError as e:
            log.error("Could not copy %s, will retry next run: %s", folder, e)

    if os.path.isdir(PARTIAL_DIR) and not os.listdir(PARTIAL_DIR):
        os.rmdir(PARTIAL_DIR)
    log.info("New folders copied: %s", ", ".join(added) if added else "none")
