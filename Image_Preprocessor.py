"""Turn raw module photos into 600x600 crops centred on the bond hole.

A photo that cannot be used is skipped with a reason; it never stops the module.
"""
import logging
import math
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
from PIL import Image

from Folder_to_Report_config import CONFIG, INPUT_ROOT, PROCESSED_ROOT, list_dirs, list_files, move_into_place

log = logging.getLogger("wirebond")

UI_BAR = 350            # height of the camera software's bar at the top of each photo
CROP = 600              # size of the saved crop
BLEND = 1200            # photos are resized to BLEND x BLEND before they are averaged
MIN_SIZE = (CROP, UI_BAR + CROP)
WORKERS = 4

GUARD_RING_CELLS = {4, 309, 385, 441}
CAL_DOT_CELLS = {30, 36, 56, 88, 150, 157, 207, 268, 298, 381, 388, 412}


class BadPhoto(Exception):
    """The photo cannot be used; the message says why."""


# ---------------------------------------------------------------- loading

def load_photo(path, min_size=MIN_SIZE):
    """Fully decode a photo as RGB, or raise BadPhoto."""
    try:
        with Image.open(path) as img:
            img.load()              # forces the whole file to be decoded
            img = img.convert("RGB")
    except Exception as e:          # PIL raises many types on damaged files
        raise BadPhoto(f"unreadable ({e})") from e
    if img.width < min_size[0] or img.height < min_size[1]:
        raise BadPhoto(f"too small ({img.width}x{img.height})")
    if all(high - low < 10 for low, high in img.getextrema()):
        raise BadPhoto("blank image")
    return img


# ---------------------------------------------------------------- names

def crop_name(module, raw_name):
    return f"{module}_{os.path.splitext(raw_name)[0]}_processed.png"


def existing_crops(module):
    """Names of every crop already saved for this module, in any category."""
    root = os.path.join(PROCESSED_ROOT, module)
    return {name for folder in list_dirs(root)
            for name in list_files(os.path.join(root, folder))}


def classify_from_filename(name):
    if re.search(r"guard|ring", name, re.I):
        return "Guard-ring"
    if re.search(r"cal|dot", name, re.I):
        return "Cal-dot"
    if re.search(r"notch|shield", name, re.I):
        return "Notch"

    # "0" is a placeholder. strip() accepts names such as "103 _104_119.png".
    parts = [p.strip() for p in os.path.splitext(name)[0].split("_")]
    cells = [int(p) for p in parts if p.isdigit() and p != "0"]
    if len(cells) == 3:
        return "Default"
    if len(cells) == 1:
        if cells[0] in GUARD_RING_CELLS:
            return "Guard-ring"
        if cells[0] in CAL_DOT_CELLS:
            return "Cal-dot"
    return "Unknown"


# ---------------------------------------------------------------- centre finding

def _between(channel, low, high):
    return (channel >= low) & (channel <= high)


def _longest_runs(mask):
    """Longest unbroken vertical run of True in each column."""
    run = np.zeros(mask.shape[1], dtype=np.int64)
    best = run.copy()
    for row in mask:
        run = (run + 1) * row
        np.maximum(best, run, out=best)
    return best


def _mass_band(hist):
    """Range holding the middle 80% of the histogram."""
    total = np.cumsum(hist)
    if total[-1] == 0:
        return 0, len(hist) - 1
    return np.searchsorted(total, 0.10 * total[-1]), np.searchsorted(total, 0.90 * total[-1])


def _centroid(mask):
    ys, xs = np.nonzero(mask)
    return (xs.mean(), ys.mean()) if len(xs) else None


def _find_sensor_center(arr):
    """Centre of the sensor-coloured area of an RGB array, or None."""
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
    mask = (_between(r, 100, 185) & _between(g, 165, 240) & (b >= 215) & (b > g) & (g > r))
    top, bottom = _mass_band(_longest_runs(mask.T))
    left, right = _mass_band(_longest_runs(mask))
    center = _centroid(mask[top:bottom, left:right])
    if center is not None:
        return center[0] + left, center[1] + top

    # Fallback: sensor-coloured or dark pixels anywhere
    sensor = _between(r, 60, 170) & _between(g, 110, 220) & (b >= 140)
    return _centroid(sensor | ((r < 20) & (g < 30) & (b < 100)))


def _blend_view(img):
    """The photo without its UI bar, resized to the common blend size."""
    return cv2.resize(np.asarray(img)[UI_BAR:], (BLEND, BLEND))


def module_center(paths, pool):
    """Average the module's Default photos and find the shared hole centre."""
    total = np.zeros((BLEND, BLEND, 3), dtype=np.uint32)
    lock = threading.Lock()

    def add(path):
        try:
            view = _blend_view(load_photo(path))
        except BadPhoto:
            return 0            # reported later, when the photo itself is cropped
        with lock:
            np.add(total, view, out=total)
        return 1

    count = sum(pool.map(add, paths))
    return _find_sensor_center((total / count).astype(np.uint8)) if count else None


def _center_default(img, shared_center):
    center = shared_center or _find_sensor_center(_blend_view(img))
    if center is None:
        return None
    return (int(center[0] * (img.width / BLEND)),
            int(center[1] * ((img.height - UI_BAR) / BLEND) + UI_BAR))


def _center_guard_ring(img):
    arr = np.asarray(img)[UI_BAR:]
    center = _centroid((arr[:, :, 0] >= 190) & (arr[:, :, 1] >= 205) & _between(arr[:, :, 2], 155, 230))
    return center and (center[0], center[1] + UI_BAR)


def _center_cal_dot(img):
    """From the largest dark blob, find the direction with the most sensor pixels
    and return the middle of that sensor segment."""
    arr = np.asarray(img)[UI_BAR:]
    h, w = arr.shape[:2]
    _, dark = cv2.threshold(cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY), 20, 255, cv2.THRESH_BINARY_INV)
    n, _, stats, centroids = cv2.connectedComponentsWithStats(dark)
    if n <= 1:
        return None
    cx, cy = centroids[1 + np.argmax(stats[1:, cv2.CC_STAT_AREA])]

    sensor = _between(arr[:, :, 0], 60, 170) & _between(arr[:, :, 1], 110, 220) & (arr[:, :, 2] >= 140)
    radii = np.arange(min(w, h) // 2)
    best = None
    for degrees in range(0, 360, 2):
        angle = math.radians(degrees)
        xs = (cx + math.cos(angle) * radii).astype(int)
        ys = (cy + math.sin(angle) * radii).astype(int)
        inside = (xs >= 0) & (xs < w) & (ys >= 0) & (ys < h)
        xs, ys = xs[inside], ys[inside]
        hits = np.flatnonzero(sensor[ys, xs])
        if len(hits) and (best is None or len(hits) > best[0]):
            a, b = hits[0], hits[-1]
            best = (len(hits), (xs[a] + xs[b]) / 2, (ys[a] + ys[b]) / 2)
    if best is None:
        return cx, cy + UI_BAR
    return best[1], best[2] + UI_BAR


def find_center(img, category, shared_center):
    if category == "Default":
        return _center_default(img, shared_center)
    if category == "Guard-ring":
        return _center_guard_ring(img)
    if category == "Cal-dot":
        return _center_cal_dot(img)
    if category == "Notch":
        return img.width // 2, img.height // 2 + 80
    return None


# ---------------------------------------------------------------- one module

def make_crop(img, category, shared_center):
    """Return (folder, image). Photos without a usable centre go to Unprocessed uncropped."""
    center = find_center(img, category, shared_center)
    if center is None:
        return "Unprocessed", img
    left, top = center[0] - CROP // 2, center[1] - CROP // 2
    return category, img.crop((left, top, left + CROP, top + CROP))


def _save_crop(img, folder, name):
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name)
    img.save(path + ".tmp", format="PNG")
    move_into_place(path + ".tmp", path)     # a half-written crop never gets the real name


def raw_photos(module):
    return sorted(f for f in list_files(os.path.join(INPUT_ROOT, module)) if f.lower().endswith(".png"))


def photos_to_crop(module):
    photos = raw_photos(module)
    done = existing_crops(module) if photos else set()
    return [f for f in photos if crop_name(module, f) not in done]


def is_usable(module, name):
    try:
        load_photo(os.path.join(INPUT_ROOT, module, name))
        return True
    except BadPhoto:
        return False


def preprocess_module(module, on_photo=lambda: None):
    """Crop every photo that has no crop yet. Returns (crops_made, {photo: reason_skipped}).

    on_photo is called after each photo, for the progress bar.
    """
    raw_dir = os.path.join(INPUT_ROOT, module)
    photos = raw_photos(module)
    todo = photos_to_crop(module)
    if not todo:
        return 0, {}

    def crop_one(name):
        try:
            img = load_photo(os.path.join(raw_dir, name))
            folder, crop = make_crop(img, classify_from_filename(name), center)
            _save_crop(crop, os.path.join(PROCESSED_ROOT, module, folder), crop_name(module, name))
            return name, None
        except BadPhoto as e:
            return name, str(e)
        except Exception as e:
            log.exception("%s: unexpected problem with %s", module, name)
            return name, f"{type(e).__name__}: {e}"
        finally:
            on_photo()

    with ThreadPoolExecutor(WORKERS) as pool:
        center = None
        if any(classify_from_filename(f) == "Default" for f in todo):
            # Use all Default photos, so a resumed module gets the same centre.
            center = module_center([os.path.join(raw_dir, f) for f in photos
                                    if classify_from_filename(f) == "Default"], pool)
        results = list(pool.map(crop_one, todo))

    skipped = {name: reason for name, reason in results if reason}
    return len(todo) - len(skipped), skipped
