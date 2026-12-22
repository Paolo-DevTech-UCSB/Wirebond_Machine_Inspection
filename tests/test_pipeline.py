"""Fast tests on synthetic photos and a fake model. Run: python -m unittest discover tests"""
import os
import shutil
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np
from PIL import Image

TMP = tempfile.mkdtemp(prefix="wirebond_test_")
os.environ["WIREBOND_BASE_DIR"] = os.path.join(TMP, "base")
os.environ["WIREBOND_PI_DIR"] = os.path.join(TMP, "pi")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import analyzing_ML_photos
import Fast_Folder_to_Report as pipeline
import Module_Reports_Singles as grading
import Text_Report
from Progress import Progress, format_time
from Folder_to_Report_config import INPUT_ROOT, PROCESSED_ROOT, REPORT_ROOT, REVIEW_ROOT
from Image_Preprocessor import classify_from_filename

PI = os.environ["WIREBOND_PI_DIR"]


def photo(path, mode="RGB", size=(1600, 1200)):
    """Green board with a sensor-coloured square and a dark hole."""
    arr = np.zeros((size[1], size[0], 3), np.uint8)
    arr[:] = (40, 120, 60)
    arr[600:900, 650:950] = (140, 200, 235)
    arr[700:800, 750:850] = (5, 5, 5)
    arr[650:680, 780:820] = (200, 220, 190)     # gold
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.fromarray(arr).convert(mode).save(path)


def cut(path, keep):
    with open(path, "rb") as f:
        data = f.read()
    with open(path, "wb") as f:
        f.write(data[:int(len(data) * keep)])


class FakeModel:
    """Finds one piece of debris in every image."""
    calls = 0

    def __call__(self, path, verbose):
        FakeModel.calls += 1
        box = SimpleNamespace(cls=[0], xyxy=[np.array([1.0, 2.0, 3.0, 4.0])])
        return [SimpleNamespace(boxes=[box], save=lambda out: shutil.copy(path, out))]


class PipelineTest(unittest.TestCase):
    def setUp(self):
        for handler in pipeline.log.handlers:
            handler.close()                     # Windows cannot delete an open log file
        shutil.rmtree(TMP, ignore_errors=True)
        os.makedirs(os.environ["WIREBOND_BASE_DIR"])
        FakeModel.calls = 0
        for target in (grading, pipeline):
            patch = mock.patch.object(target, "get_model", FakeModel)
            patch.start()
            self.addCleanup(patch.stop)

    @classmethod
    def tearDownClass(cls):
        for handler in pipeline.log.handlers:
            handler.close()
        shutil.rmtree(TMP, ignore_errors=True)

    def stats(self, module):
        return Text_Report.parse_module_report(os.path.join(REPORT_ROOT, module, "module_report.txt"))

    def test_bad_photos_do_not_stop_the_run(self):
        photo(f"{PI}/M1/1_2_3.png")
        photo(f"{PI}/M1/4_5_6.png", mode="RGBA")
        photo(f"{PI}/M1/7_8_9.png", mode="L")
        photo(f"{PI}/M1/guard _ring_4_   .png")
        photo(f"{PI}/M1/cal_dot_30.png")
        photo(f"{PI}/M1/shield_notch_top_.png")
        photo(f"{PI}/M1/10_11_12.png")
        cut(f"{PI}/M1/10_11_12.png", 0.5)
        photo(f"{PI}/M1/unknown name.png")
        photo(f"{PI}/M1/13_14_15.png", size=(1600, 960))
        photo(f"{PI}/M1/16_17_18.png")
        cut(f"{PI}/M1/16_17_18.png", 0)
        with open(f"{PI}/M1/19_20_21.png", "w") as f:
            f.write("not an image")
        Image.new("RGB", (1600, 1200)).save(f"{PI}/M1/22_23_24.png")
        photo(f"{PI}/M2/1_2_3.png")
        cut(f"{PI}/M2/1_2_3.png", 0.3)
        os.makedirs(f"{PI}/M3")
        photo(f"{PI}/M4/1_2_3.png")

        self.assertEqual(pipeline.main(), 0)
        self.assertEqual(self.stats("M1")["Skipped images"], 5)
        self.assertEqual(self.stats("M1")["Total images"], 6)
        self.assertFalse(os.path.exists(os.path.join(REPORT_ROOT, "M2", "module_report.txt")))
        self.assertEqual(self.stats("M4")["flags"], "debris")
        # a name with spaces must reach the review folder too
        self.assertIn("M1_guard _ring_4_   _processed.png",
                      os.listdir(os.path.join(REVIEW_ROOT, "M1_photos_need_review")))

        calls = FakeModel.calls
        pipeline.main()
        self.assertEqual(FakeModel.calls, calls, "finished modules must not be graded again")

    def test_late_and_repaired_photos_reopen_the_module(self):
        photo(f"{PI}/M1/1_2_3.png")
        photo(f"{PI}/M1/4_5_6.png")
        cut(f"{PI}/M1/4_5_6.png", 0.5)
        pipeline.main()
        self.assertEqual(self.stats("M1")["Total images"], 1)
        photo(f"{PI}/M1/4_5_6.png")
        photo(f"{PI}/M1/7_8_9.png")
        pipeline.main()
        self.assertEqual(self.stats("M1")["Total images"], 3)
        self.assertEqual(self.stats("M1")["Skipped images"], 0)

    def test_similar_names_are_not_mistaken_for_each_other(self):
        photo(f"{PI}/M1/110_22_23.png")
        pipeline.main()
        photo(f"{PI}/M1/10_22_23.png")
        pipeline.main()
        self.assertEqual(self.stats("M1")["Total images"], 2)

    def test_folder_removed_from_input_is_not_copied_back(self):
        photo(f"{PI}/M1/1_2_3.png")
        pipeline.main()
        shutil.rmtree(os.path.join(INPUT_ROOT, "M1"))
        pipeline.main()
        self.assertFalse(os.path.exists(os.path.join(INPUT_ROOT, "M1")))

    def test_one_failing_module_does_not_stop_the_others(self):
        photo(f"{PI}/M1/1_2_3.png")
        photo(f"{PI}/M2/1_2_3.png")
        real = pipeline.preprocess_module

        def flaky(module, on_photo):
            if module == "M1":
                raise OSError("disk problem")
            return real(module, on_photo)

        with mock.patch.object(pipeline, "preprocess_module", flaky):
            self.assertEqual(pipeline.main(), 1)
        self.assertEqual(self.stats("M2")["Total images"], 1)
        self.assertEqual(pipeline.main(), 0)
        self.assertEqual(self.stats("M1")["Total images"], 1)

    def test_briefly_locked_folder_is_retried(self):
        photo(f"{PI}/M1/1_2_3.png")
        real, calls = os.replace, []

        def locked_once(src, dst):
            calls.append(src)
            if len(calls) == 1:
                raise PermissionError("locked")
            return real(src, dst)

        with mock.patch("os.replace", locked_once):
            pipeline.main()
        self.assertEqual(self.stats("M1")["Total images"], 1)

    def test_plan_ignores_finished_modules_with_only_bad_photos(self):
        photo(f"{PI}/M1/1_2_3.png")
        photo(f"{PI}/M1/4_5_6.png")
        cut(f"{PI}/M1/4_5_6.png", 0.5)
        pipeline.main()
        self.assertEqual(pipeline.plan_work(), ({"M1": (1, 0)}, {}))

    def test_eta_follows_the_real_speed(self):
        progress = Progress({"A": (100, 400), "B": (100, 400)})
        self.assertAlmostEqual(progress.eta(), 218)
        progress.start()
        progress.begin_module("A")
        for _ in range(100):
            progress.cropped()
        for _ in range(400):
            progress.graded()
        progress.end_module()
        progress.started -= 218             # took twice as long as expected
        self.assertGreater(progress.eta(), 180)
        self.assertLess(progress.eta(), 218)
        progress.begin_module("B")
        progress.end_module()               # everything skipped
        self.assertEqual(progress.eta(), 0)
        self.assertEqual(format_time(3725), "1 h 02 min")

    def test_classify(self):
        for name, expected in {
            "1_2_3.png": "Default", "103 _104_119.png": "Default", "caldot 150__.png": "Cal-dot",
            "guard _ring_71_   .png": "Guard-ring", "bot left shield __.png": "Notch",
            "309_0_0.png": "Guard-ring", "30_0_0.png": "Cal-dot", "111_0_0.png": "Unknown",
        }.items():
            self.assertEqual(classify_from_filename(name), expected, name)


if __name__ == "__main__":
    unittest.main()
