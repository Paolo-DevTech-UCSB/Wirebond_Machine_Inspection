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

    "MODEL_PATH": os.path.join(REPO_DIR, "runs", "detect", "train-12", "weights", "best.pt"),
}

CLASS_NAMES = {
    0: "debris",
    1: "disfigured_bond",
    2: "missing_bond",
    3: "tape_in_hole",
    4: "three_bonds",
}

INPUT_ROOT = os.path.join(CONFIG["BASE_DIR"], CONFIG["INPUT_DIR"])
PROCESSED_ROOT = os.path.join(CONFIG["BASE_DIR"], CONFIG["PROCESSED_DIR"])
REPORT_ROOT = os.path.join(CONFIG["BASE_DIR"], CONFIG["REPORT_DIR"])
REVIEW_ROOT = os.path.join(CONFIG["BASE_DIR"], CONFIG["REVIEW_DIR"])
REPORT_NAME = "module_report.txt"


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
