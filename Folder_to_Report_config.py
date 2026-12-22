"""All paths and settings for the wirebond pipeline live here."""
import os
import time

REPO_DIR = os.path.dirname(os.path.abspath(__file__))

CONFIG = {
    # The two environment variables let the tests run on a throwaway folder.
    "BASE_DIR": os.environ.get("WIREBOND_BASE_DIR", r"C:/Users/hep/Desktop/Wirebond_Inspector"),
    "PI_PHOTOS_DIR": os.environ.get("WIREBOND_PI_DIR", r"C:/Users/hep/Downloads/PiPhotos"),

    "INPUT_DIR": "Input Module Folders",
    "PROCESSED_DIR": "Processed Module Folders",
    "REPORT_DIR": "Report Module Folders",
    "REVIEW_DIR": "Images_To_Review",
    "NEW_TRAINING_DIR": "New Training Photos Folders",

    "MODULE_OUTPUT_FOLDERS": [
        "Cal-dot",
        "Guard-ring",
        "Default",
        "Unprocessed"
    ],
    # Only crops in these folders are sent to the model.
    "GRADED_FOLDERS": ["Default", "Guard-ring", "Cal-dot"],

    # A module is red in the table from this many detections that are not three_bonds,
    # per 100 images. Lower it to see more red.
    "RED_PER_100_IMAGES": 20,
    # Modules graded longer ago than this are left out of the table (nothing is deleted).
    "TABLE_DAYS": 30,
    # At most this many modules are listed, newest first.
    "TABLE_ROWS": 40,

    "MODEL_PATH": os.path.join(REPO_DIR, "runs", "detect", "train-12", "weights", "best.pt"),
}

CLASS_NAMES = {
    0: "debris",
    1: "disfigured_bond",
    2: "missing_bond",
    3: "tape_in_hole",
    4: "three_bonds",
}

# Reason given for a healthy photo that was not graded. Any other reason means the file is bad.
UNRECOGNIZED = "name or centre not recognised, see the Unprocessed folder"

INPUT_ROOT = os.path.join(CONFIG["BASE_DIR"], CONFIG["INPUT_DIR"])
PROCESSED_ROOT = os.path.join(CONFIG["BASE_DIR"], CONFIG["PROCESSED_DIR"])
REPORT_ROOT = os.path.join(CONFIG["BASE_DIR"], CONFIG["REPORT_DIR"])
REVIEW_ROOT = os.path.join(CONFIG["BASE_DIR"], CONFIG["REVIEW_DIR"])
REPORT_NAME = "module_report.txt"


def review_dir(module):
    return os.path.join(REVIEW_ROOT, f"{module}_photos_need_review")


def move_into_place(src, dst):
    """Rename src to dst. Virus scanners can lock new files for a moment, so retry for about 5 s."""
    for attempt in range(10):
        try:
            return os.replace(src, dst)
        except PermissionError:
            if attempt == 9:
                raise
            time.sleep(0.5)


def list_dirs(root):
    """Names of the folders directly inside root, sorted. Empty if root is missing."""
    if not os.path.isdir(root):
        return []
    with os.scandir(root) as entries:
        return sorted(e.name for e in entries if e.is_dir())


def list_files(root):
    """{name: os.stat_result} for files directly inside root. Empty if root is missing."""
    if not os.path.isdir(root):
        return {}
    with os.scandir(root) as entries:
        return {e.name: e.stat() for e in entries if e.is_file()}
