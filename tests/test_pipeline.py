"""Fast tests on synthetic photos and a fake model. Run: python -m unittest discover tests"""
import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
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
from Dashboard import Dashboard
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
        stdin = mock.patch("sys.stdin", io.StringIO())      # no questions during tests
        stdin.start()
        self.addCleanup(stdin.stop)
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
        self.assertEqual(self.stats("M1")["corrupted"], 4)
        self.assertEqual(self.stats("M1")["unrecognized"], 1)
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
        self.assertEqual(self.stats("M1")["corrupted"], 0)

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

    def test_table_is_sorted_by_date_and_coloured(self):
        for i, (module, debris, skipped) in enumerate([("B", 20, 0), ("C", 19, 0), ("A", 0, 0), ("D", 0, 1)]):
            path = os.path.join(REPORT_ROOT, module, "module_report.txt")
            os.makedirs(os.path.dirname(path))
            with open(path, "w") as f:
                f.write(f"Total images: 100\nTotal detections: {200 + debris}\n"
                        f"debris: {debris}\nthree_bonds: 200\n\nSkipped images (not graded):\n"
                        + skipped * "  x - y.png - unreadable (cut off)\n  1_2_0.png - name or centre "
                                    "not recognised, see the Unprocessed folder\n")
            when = time.time() - 1000 + i
            os.utime(path, (when, when))
        old = os.path.join(REPORT_ROOT, "OLD", "module_report.txt")
        os.makedirs(os.path.dirname(old))
        shutil.copy(path, old)
        os.utime(old, (time.time() - 31 * 86400,) * 2)
        out = io.StringIO()
        out.isatty = lambda: True
        with mock.patch("sys.stdout", out):
            Text_Report.Main()
        lines = out.getvalue().splitlines()
        first = next(i for i, line in enumerate(lines) if line.startswith("----")) + 1
        rows = lines[first:first + 4]
        self.assertNotIn("\033]8", out.getvalue(), "no links in the classic console")
        self.assertTrue(rows[0].startswith("1   | D"))
        self.assertTrue(rows[1].startswith(Text_Report.GREEN + "2   | A"))
        self.assertTrue(rows[2].startswith("3   | C"))
        self.assertTrue(rows[3].startswith(Text_Report.RED + "4   | B"))
        self.assertIn(Text_Report.TAG_COLORS["corrupted"] + "1 ", rows[0])
        self.assertIn("corrupted", rows[0])
        self.assertIn("unrecognized", rows[0])
        self.assertIn(Text_Report.TAG_COLORS["debris"] + "debris" + Text_Report.RESET + Text_Report.RED, rows[3])
        self.assertNotIn("OLD", out.getvalue())

    def test_links_and_table_order(self):
        photo(f"{PI}/M1/1_2_3.png")
        pipeline.main()
        with mock.patch.dict(os.environ, WT_SESSION="x"):
            link = Text_Report.link_to_review("M1", "M1   ")
            self.assertEqual(Text_Report.link_to_review("NONE", "NONE "), "NONE ")
        self.assertIn("file:///", link)
        self.assertIn("Images_To_Review/M1_photos_need_review", link)
        # nothing to do: the table is printed once; new work: before and after
        with mock.patch.object(Text_Report, "Main", return_value=[]) as table:
            pipeline.main()
            self.assertEqual(table.call_count, 1)
            photo(f"{PI}/M2/1_2_3.png")
            pipeline.main()
            self.assertEqual(table.call_count, 3)

    def test_show_more(self):
        for i in range(1, 6):
            photo(f"{PI}/ABC000{i}/1_2_3.png")
        out = io.StringIO()
        out.isatty = lambda: True
        with mock.patch.dict(Text_Report.CONFIG, TABLE_ROWS=2), mock.patch.dict(os.environ, WT_SESSION="x"):
            pipeline.main()
            with mock.patch("sys.stdout", out):
                listed = Text_Report.Main()
            self.assertEqual(listed, ["ABC0005", "ABC0004"])
            with mock.patch("builtins.input", side_effect=["m", "3", "m", "m", "5", ""]), \
                    mock.patch("os.startfile") as opened:
                analyzing_ML_photos.open_review_folders(listed)
        self.assertEqual([os.path.basename(c.args[0])[:7] for c in opened.call_args_list],
                         ["ABC0003", "ABC0001"])

    def test_dashboard(self):
        for module in ("M1", "M2"):
            photo(f"{PI}/{module}/1_2_3.png")
        pipeline.main()
        dashboard = Dashboard()
        with mock.patch("webbrowser.open"):
            url = dashboard.start()
        self.addCleanup(dashboard.server.server_close)
        self.addCleanup(dashboard.server.shutdown)

        def call(path, body=None, **headers):
            data = json.dumps(body).encode() if body is not None else None
            try:
                with urllib.request.urlopen(urllib.request.Request(url + path, data, headers)) as r:
                    return r.status, r.read()
            except urllib.error.HTTPError as e:
                e.close()
                return e.code, b""

        ok = {"X-Wirebond": "1"}
        self.assertIn(b"Wirebond inspector", call("")[1])
        self.assertEqual(len(json.loads(call("table")[1])["rows"]), 2)
        self.assertEqual(json.loads(call("state")[1])["version"], 1)
        with mock.patch("os.startfile") as opened:
            self.assertEqual(call("open", {"module": "M1"}, **ok)[0], 200)
            self.assertEqual(call("open", {"module": "M1"})[0], 403)                      # another web site
            self.assertEqual(call("open", {"module": "M1"}, Host="evil.example", **ok)[0], 403)
            self.assertEqual(call("open", {"module": "../../Windows"}, **ok)[0], 404)
            self.assertEqual(call("open", ["M1"], **ok)[0], 400)
        self.assertEqual(opened.call_count, 1)

    def test_notch_images_are_always_reviewed(self):
        photo(f"{PI}/M1/1_2_3.png")
        photo(f"{PI}/M1/shield_notch_top_   .png")
        with mock.patch.object(analyzing_ML_photos, "find_problem_images", return_value=set()):
            pipeline.main()
        self.assertIn("M1_shield_notch_top_   _processed.png",
                      os.listdir(os.path.join(REVIEW_ROOT, "M1_photos_need_review")))

    def test_open_review_folder(self):
        for module in ("ABC0001", "ABC0002"):
            photo(f"{PI}/{module}/1_2_3.png")
        pipeline.main()
        with mock.patch("builtins.input", side_effect=["2", "0002", "abc", "99", ""]), \
                mock.patch("os.startfile") as opened:
            analyzing_ML_photos.open_review_folders(["ABC0002", "ABC0001"])
        self.assertEqual([os.path.basename(c.args[0])[:7] for c in opened.call_args_list],
                         ["ABC0001", "ABC0002"])

    def test_classify(self):
        for name, expected in {
            "1_2_3.png": "Default", "103 _104_119.png": "Default", "caldot 150__.png": "Cal-dot",
            "guard _ring_71_   .png": "Guard-ring", "bot left shield __.png": "Notch",
            "309_0_0.png": "Guard-ring", "30_0_0.png": "Cal-dot", "111_0_0.png": "Unknown",
        }.items():
            self.assertEqual(classify_from_filename(name), expected, name)


if __name__ == "__main__":
    unittest.main()
