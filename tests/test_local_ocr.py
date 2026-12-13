"""Pure geometry of the on-device pipeline (no models needed)."""

import unittest

import numpy as np

from mofu.core.boxes import contact_padded, drop_nested, label_candidates
from mofu.core.detector_io import letterbox
from mofu.core.detectors import DETECTOR_LABELS, DetectSettings, split_dot_columns, tighten_to_ink

HUGE = (1016, 13, 1445, 1297)
TIGHT = (1106, 657, 1196, 837)


class TestNestedBoxes(unittest.TestCase):
    def test_a_barely_believed_box_around_a_sure_one_is_dropped(self) -> None:
        self.assertEqual(drop_nested([(*HUGE, 0.05), (*TIGHT, 0.88)]), [TIGHT])

    def test_a_part_of_a_block_gives_way_to_the_whole_block(self) -> None:
        whole, part = (100, 100, 200, 300), (150, 100, 200, 220)
        self.assertEqual(drop_nested([(*part, 0.80), (*whole, 0.60)]), [whole])

    def test_separate_blocks_are_all_kept(self) -> None:
        a, b = (0, 0, 50, 50), (100, 0, 150, 50)
        self.assertEqual(sorted(drop_nested([(*a, 0.9), (*b, 0.1)])), [a, b])



class TestWhyEachBoxIsUsedOrNot(unittest.TestCase):
    def test_every_candidate_is_labelled(self) -> None:
        found = [(*TIGHT, 0.88, 0), (*HUGE, 0.30, 0), (0, 0, 40, 40, 0.02, 0), (100, 0, 140, 40, 0.30, 1)]
        labelled = label_candidates(found, 0.25)
        self.assertEqual([item["state"] for item in labelled], ["keep", "filtered", "below", "keep"])
        self.assertTrue(labelled[3]["sfx"])                        # a sound effect is kept, and flagged as one


class TestContactPadding(unittest.TestCase):
    BOX = (100, 100, 140, 300)                      # short side 40: a 0.35 cap is 14 px

    def test_a_lone_box_grows_by_the_cap_on_every_side(self) -> None:
        self.assertEqual(contact_padded(self.BOX, [], 1000, 1000, 0.35), (86, 86, 154, 314))

    def test_it_stops_halfway_to_a_neighbour(self) -> None:
        neighbour = (150, 120, 190, 280)            # 10 px to the right
        self.assertEqual(contact_padded(self.BOX, [neighbour], 1000, 1000, 0.35), (86, 86, 145, 314))

    def test_a_diagonal_neighbour_limits_only_one_side(self) -> None:
        neighbour = (148, 310, 190, 400)            # 8 px right, 10 px below
        self.assertEqual(contact_padded(self.BOX, [neighbour], 1000, 1000, 0.35), (86, 86, 154, 305))

    def test_its_own_candidate_and_a_stray_around_it_do_not_block(self) -> None:
        own, stray = (98, 98, 142, 302), (0, 0, 900, 900)
        self.assertEqual(contact_padded(self.BOX, [own, stray], 1000, 1000, 0.35), (86, 86, 154, 314))

    def test_an_overlapping_neighbour_stops_that_side_only(self) -> None:
        neighbour = (135, 100, 180, 300)
        self.assertEqual(contact_padded(self.BOX, [neighbour], 1000, 1000, 0.35), (86, 86, 140, 314))

    def test_the_page_edge_is_respected(self) -> None:
        self.assertEqual(contact_padded((2, 2, 42, 200), [], 50, 205, 0.35), (0, 0, 50, 205))


class TestTighteningOntoInk(unittest.TestCase):
    def test_a_character_poking_out_of_the_box_stays_whole(self) -> None:
        page = np.full((300, 300), 255, np.uint8)
        page[100:130, 100:130] = 0
        page[140:170, 100:130] = 0
        page[180:212, 100:130] = 0                     # ends 4 px below the detector's box
        self.assertEqual(tighten_to_ink(page, (90, 90, 140, 208)), (100, 100, 130, 212))

    def test_a_frame_running_past_the_box_is_not_lettering(self) -> None:
        page = np.full((300, 300), 255, np.uint8)
        page[100:130, 100:130] = 0
        page[0:300, 145:148] = 0                       # a panel line crossing the box
        self.assertEqual(tighten_to_ink(page, (90, 90, 150, 160)), (100, 100, 130, 130))


class TestDotColumns(unittest.TestCase):
    @staticmethod
    def page(columns: tuple) -> np.ndarray:
        page = np.full((300, 300), 255, np.uint8)
        for x in columns:
            for y in range(100, 200, 16):
                page[y:y + 8, x:x + 8] = 0
        return page

    def test_each_column_of_dots_is_its_own_line(self) -> None:
        parts = split_dot_columns(self.page((100, 145, 190)), (100, 100, 198, 204))
        self.assertEqual(parts, [(100, 100, 108, 204), (145, 100, 153, 204), (190, 100, 198, 204)])

    def test_one_column_is_left_alone(self) -> None:
        self.assertEqual(split_dot_columns(self.page((100,)), (100, 100, 108, 204)), [(100, 100, 108, 204)])

    def test_a_box_with_a_letter_in_it_is_never_split(self) -> None:
        page = self.page((100, 145))
        page[100:140, 200:240] = 0
        self.assertEqual(split_dot_columns(page, (100, 100, 240, 204)), [(100, 100, 240, 204)])


class TestDroppedDetector(unittest.TestCase):
    def test_comic_text_detector_is_not_offered_and_a_saved_choice_falls_back(self) -> None:
        self.assertNotIn("ctd", DETECTOR_LABELS)
        saved = {"detector": "ctd", "conf": 0.25, "imgsz": 1024}
        self.assertEqual(DetectSettings.from_dict(saved), DetectSettings())


class TestLetterbox(unittest.TestCase):
    def test_the_long_side_takes_the_size_and_the_short_one_is_padded_to_a_step_of_32(self) -> None:
        canvas, scale, pad = letterbox(np.zeros((2048, 1445, 3), np.uint8), 1536)
        self.assertEqual((canvas.shape, scale, pad), ((1536, 1088, 3), 0.75, (2, 0)))
        self.assertEqual(int(canvas[0, 0, 0]), 114)
        self.assertEqual(int(canvas[0, 2, 0]), 0)


if __name__ == "__main__":
    unittest.main()
