"""Pure geometry of the on-device pipeline (no models needed)."""

import unittest
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw

from mofu.core import panels as layout
from mofu.core import ruby
from mofu.core.boxes import (
    contact_padded,
    drop_nested,
    even_columns,
    join_passages,
    label_candidates,
    level_line_apart,
    parted_columns,
    reading_order,
    same_row,
    to_the_end,
)
from mofu.core.detectors import (
    DETECTOR_LABELS,
    DetectSettings,
    is_dark_ground,
    letterbox,
    split_dot_columns,
    tighten_to_ink,
)
from mofu.core.local_ocr import PART_AGAIN, LocalOcr, one_letter_mended, without_edges
from mofu.core.reading_checks import (
    agreed_kanji,
    cry_vowels_small,
    end_put_back,
    latin_choice,
    letter_put_back,
    outvoted,
    region_choice,
    reread_kanji,
    same_but_code,
    second_thoughts,
    unshared_choice,
    vowels_kept_small,
)

HUGE = (1016, 13, 1445, 1297)
TIGHT = (1106, 657, 1196, 837)


class TestNestedBoxes(unittest.TestCase):
    def test_a_reading_is_held_against_its_own_end_of_the_strip(self) -> None:
        """The strip over 村叶 was read ゆめむらかなん, one kana off: かなえ is still what its end says."""
        self.assertEqual(ruby.attach("夢村叶", ["ゆめむら かなえ"], lambda: "夢｜村叶《ゆめむらかなん》", None, lambda: []),
                         "｜夢村《ゆめむら》｜叶《かなえ》")

    def test_everyday_words_with_their_own_reading_are_known_inside_longer_ones(self) -> None:
        for word, reading in (("今日", "きょう"), ("今日一日", "きょういちにち"), ("兄様", "にいさま"), ("冗談", "じょうだん")):
            self.assertTrue(ruby._can_read(word, ruby._loose(reading)), word)
        self.assertFalse(ruby._can_read("今日", "にいさま"))
        listed = ["にいさま きょういちにち", "わたし にいさま"]
        self.assertEqual(
            ruby.attach("お兄様には今日一日私のお兄様で", listed, lambda: "", lambda: listed, lambda: [(1, 3), (5, 10), (12, 14)]),
            "お｜兄様《にいさま》には｜今日一日《きょういちにち》｜私《わたし》のお｜兄様《にいさま》で")

    def test_a_strip_the_dictionary_knows_beats_a_listed_reading_it_does_not(self) -> None:
        def laid(listed: str, strip: str, text: str = "全員を", closer: str = "") -> str:
            return ruby.attach(text, [listed], lambda: strip, lambda: [closer or listed], lambda: [(0, 2)])

        self.assertEqual(laid("たんいん", "｜全員《ぜんいん》を"), "｜全員《ぜんいん》を")
        self.assertEqual(laid("たんいん", "｜全員《せんい》を"), "｜全員《たんいん》を")     # the strip is no better
        self.assertEqual(laid("かなえ", "｜叶《かな》の", "叶の"), "｜叶《かなえ》の")          # the strip lost a kana
        self.assertEqual(laid("チーム", "｜全員《ぜんいん》を"), "｜全員《チーム》を")        # the author's own
        self.assertEqual(laid("きょう", "｜今日《きよう》を", "今日を"), "｜今日《きょう》を")

    def test_an_own_reading_covers_the_one_kanji_left_bare_beside_it(self) -> None:
        self.assertEqual(ruby._whole_name("真姫亜は", [((1, 3), 0, "マキア")]), [((0, 3), 0, "マキア")])
        self.assertEqual(ruby._whole_name("大学生は", [((1, 3), 0, "がくせい")]), [((1, 3), 0, "がくせい")])
        # 美味 is said うま: the word list knows, so 飯 before it is a word of its own
        self.assertEqual(ruby._whole_name("母さんの飯美味そう", [((5, 7), 0, "うま")]), [((5, 7), 0, "うま")])

    def test_the_printed_furigana_tells_a_misread_kanji(self) -> None:
        # 課殺 is never said ぼうさつ, and the second reader saw 謀殺, which is
        fix = ruby.right_kanji
        self.assertEqual(fix("｜課殺《ぼうさつ》される", lambda: "謀殺される"), "｜謀殺《ぼうさつ》される")
        self.assertEqual(fix("それほど｜敬慶《けいけん》な", lambda: "それほど敬虔な"), "それほど｜敬虔《けいけん》な")
        for marked, seen in (("｜課殺《ぼうさつ》される", "課殺される"),           # it saw the same
                             ("｜課殺《ぼうさつ》される", "暗殺される"),           # what it saw is not said so either
                             ("｜真姫亜《マキア》は", "真姫重は"),                 # the author's own reading
                             ("｜謀殺《ぼうさつ》される", "課殺される")):          # the first reader had it right
            self.assertEqual(fix(marked, lambda seen=seen: seen), marked)
        # the wrong letter also sent the furigana to its neighbour: it is attached anew to the words the other one saw
        def attach(text: str, *listed: str) -> str:
            return ruby.attach(text, list(listed), lambda: text, None, lambda: [])

        self.assertEqual(fix("｜医官《いかん》による橙｜屍結果《けんしけっか》では", lambda: "医官による検屍結果では",
                             lambda t: attach(t, "いかん けんしけっか")).replace("｜", ""), "医官《いかん》による検屍結果《けんしけっか》では")
        kept = "｜医官《いかん》による橙｜屍結果《けんしけっか》では"
        self.assertEqual(fix(kept, lambda: "医官による暗屍結果では", lambda t: attach(t, "いかん けんしけっか")), kept)

    def test_the_line_reader_gives_the_kanji_the_furigana_asks_for(self) -> None:
        ocr = LocalOcr()
        gray = np.full((140, 90), 255, np.uint8)
        gray[10:120, 12:32] = gray[10:120, 50:70] = 0
        page, asked = Image.fromarray(gray).convert("RGB"), []

        class Lines:
            def read(self, picture: Image.Image) -> str:
                asked.append(picture.size)
                return ("わたしは", "「菫野」さん")[len(asked) - 1]

        ocr._line_helper = lambda: Lines()
        with mock.patch.object(ruby, "strips", lambda *_a: ([(12, 10, 32, 120), (50, 10, 70, 120)], [])):
            self.assertEqual(ocr._kanji_by_line_reader(page, gray, (5, 5, 80, 130), "わたしは「｜董野《すみれの》」さん"),
                             "わたしは「｜菫野《すみれの》」さん")
        self.assertEqual(len(asked), 2)
        self.assertEqual(ocr._kanji_by_line_reader(page, gray, (5, 5, 80, 130), "「｜菫野《すみれの》」さん"), "「｜菫野《すみれの》」さん")
        self.assertEqual(len(asked), 2)                                       # nothing odd: nobody is asked

    def test_two_other_readers_do_not_undo_what_the_first_one_has_right(self) -> None:
        # ゜ on a loanword the author chose (パターン over 属性): no dictionary can tell, so the first reader's stays
        def says(marked: str):
            return lambda text: marked
        kept, slip = "｜属性《パターン》が", "｜属性《バターン》が"
        self.assertEqual(ruby.settle(kept, says(slip), says(slip)), kept)
        # はい is how 入 is said: it is not moved onto the word before, wherever the others place it
        kept, moved = "チームに｜入《はい》るか", "｜チーム《はい》に入るか"
        self.assertEqual(ruby.settle(kept, says(moved), says(moved)), kept)

    def test_two_readers_settle_the_voicing_marks_of_a_third(self) -> None:
        def same(reading: str) -> Callable[[str], str]:
            return lambda text: f"｜{text[:-1]}《{reading}》{text[-1]}"

        settle = ruby.settle_voicing
        self.assertEqual(settle("｜咎《とが》めに", lambda _: "｜咎《とか》めに", lambda _: "｜咎《とか》めに"), "｜咎《とが》めに")    # 咎人, とがにん
        self.assertEqual(settle("｜引退《いんだい》だ", same("いんたい"), same("いんたい")), "｜引退《いんたい》だ")
        self.assertEqual(settle("｜引退《いんだい》だ", same("いんたい"), same("いんだい")), "｜引退《いんだい》だ")
        self.assertEqual(settle("｜引退《いんだい》だ", same("えんたい"), same("えんたい")), "｜引退《いんだい》だ")
        self.assertEqual(settle("｜今度《こんど》は", same("こんと"), same("こんと")), "｜今度《こんど》は")

    def test_the_later_part_of_a_compound_is_voiced_as_the_word_list_says(self) -> None:
        self.assertEqual(ruby.voiced_inside("｜馬鹿《ばか》｜力《ちから》だけが"), "｜馬鹿《ばか》｜力《ぢから》だけが")
        self.assertEqual(ruby.voiced_inside("いて｜練習《れんしゅう》｜試合《しあい》に"), "いて｜練習《れんしゅう》｜試合《じあい》に")
        for kept in ("｜力《ちから》だけが", "｜馬鹿《バカ》｜力《ちから》", "｜馬鹿《ばか》な｜力《ちから》", "｜神道《しんどう》"):
            self.assertEqual(ruby.voiced_inside(kept), kept)

    def test_the_word_list_settles_marks_only_and_not_what_another_reader_sees_too(self) -> None:
        def sees(marked: str) -> Callable[[str], str]:
            return lambda text: marked or text

        def settled(marked: str, second: str = "", third: str = "") -> str:
            return ruby.settle(marked, sees(second), sees(third))

        self.assertEqual(settled("｜完璧《かんべき》じゃない"), "｜完璧《かんぺき》じゃない")
        self.assertEqual(settled("｜役作《やくつく》り"), "｜役作《やくづく》り")
        for kept in ("｜神道無念流《しんどうむねんりゅう》か", "メンバー｜不足《ぶそく》で", "｜水田《ミズダ》は", "｜全員《チーム》を",
                     "｜一匹狼《いっぴきおおかみ》"):
            self.assertEqual(settled(kept, kept), kept)
        self.assertEqual(settled("｜水田《ミズダ》は"), "｜水田《ミズダ》は")
        self.assertEqual(settled("甘い｜物好《ものす》き?", "甘い｜物《もの》｜好《す》き?"), "甘い｜物好《ものす》き?")
        self.assertEqual(settled("魔族を｜一掃《いつぞう》する", "魔族を｜一掃《っそう》する"), "魔族を｜一掃《いっそう》する")
        self.assertEqual(settled("｜叶《かなえ》の", "｜叶《かな》の", "｜叶《かな》の"), "｜叶《かなえ》の")
        self.assertEqual(settled("メンバー｜不足《ぶそく》で"), "メンバー｜不足《ぶそく》で")

    def test_a_small_tsu_is_taken_only_when_a_larger_look_sees_it(self) -> None:
        self.assertEqual(ruby.small_tsu("100｜回達成《かいたつせい》!!", lambda: ["かい たっ せい"]), "100｜回達成《かいたっせい》!!")
        self.assertEqual(ruby.small_tsu("最前｜列席《れつせき》に", lambda: ["れつ せき"]), "最前｜列席《れつせき》に")
        self.assertEqual(ruby.small_tsu("｜達成《たつせい》", lambda: ["っ", "はっぱい"]), "｜達成《たつせい》")
        never = mock.Mock(side_effect=AssertionError)
        self.assertEqual(ruby.small_tsu("｜毎月《まいつき》｜使《つか》う", never), "｜毎月《まいつき》｜使《つか》う")
        # a word no list knows, printed with a full-size つ: every larger look must have it so
        rare = "｜六楔臣《ろくけっしん》"
        self.assertEqual(ruby.small_tsu(rare, lambda: ["ろくけつしん", "ろく けつ しん"]), "｜六楔臣《ろくけつしん》")
        self.assertEqual(ruby.small_tsu(rare, lambda: ["ろくけつしん", "ろくけっしん"]), rare)
        self.assertEqual(ruby.small_tsu("｜一掃《いっそう》", never), "｜一掃《いっそう》")

    def test_a_half_read_word_is_taken_from_a_look_that_reads_all_of_it(self) -> None:
        half = "｜級《きゅう》が｜依頼《いらい》料の｜高《たか》い"
        self.assertEqual(ruby.fuller(half, "｜級《きょう》が｜依頼料《いらいりょう》の高い"),
                         "｜級《きゅう》が｜依頼料《いらいりょう》の｜高《たか》い")
        self.assertEqual(ruby.fuller(half, "級が｜依頼料《いらいきょう》の高い"), half)
        self.assertEqual(ruby.fuller("二｜面性《めんせい》が", "二｜面性《めんせい》が"), "二｜面性《めんせい》が")
        self.assertEqual(ruby.half_read("｜毎月《まいつき》の本"), [])      # a word with no kana at all is not half read

    def test_kana_set_far_apart_beside_a_kanji_are_drawn_together(self) -> None:
        """つ   う over 痛 was read っちう: with the two close together it is read right."""
        def page(second: int) -> tuple:
            gray = np.full((300, 260), 255, np.uint8)
            for top in (22, 142):
                gray[top:top + 96, 22:112] = 0                       # two kanji
            for top in (40, 60, 150, second):
                gray[top:top + 14, 124:138] = 0                      # and two kana beside each
            image = Image.fromarray(gray).convert("RGB")
            return ruby.closed_up(image, gray, (20, 20, 142, 260), "肉痛"), gray

        closed, before = page(210)
        after = np.asarray(closed.convert("L"))
        rows = np.flatnonzero((after[140:260, 124:138] < 140).any(axis=1))
        self.assertEqual(len(rows), 28)                              # both kana are whole
        self.assertLess(int(np.diff(rows).max()), 8)
        np.testing.assert_array_equal(after[:140], before[:140])     # the word above and the kanji are untouched
        np.testing.assert_array_equal(after[:, :115], before[:, :115])
        self.assertIsNone(page(170)[0])                              # already close: nothing to look at again

    def test_two_readers_put_a_stray_reading_right(self) -> None:
        def settled(marked: str, second: str, third: str) -> str:
            return ruby.settle(marked, lambda _: second, lambda _: third)

        right = "彼の｜精神面《メンタル》は意味をなさない"
        self.assertEqual(settled("彼の精神面は｜意味《メンタル》をなさない", right, right), right)
        self.assertEqual(settled("彼の精神面は｜意味《メンタル》をなさない", right, "彼の精神面は意味をなさない"),
                         "彼の精神面は｜意味《メンタル》をなさない")
        self.assertEqual(settled("｜一杯《ばい》まで", "｜一杯《ばい》まで", "｜一杯《ばい》まで"), "一｜杯《ばい》まで")
        self.assertEqual(settled("｜GET《ゲット》する", "GETする", "GETする"), "｜GET《ゲット》する")   # too small for the others
        self.assertEqual(settled("｜千恵達《えたす》。", "｜千恵達《ちえたち》。", "｜千恵達《あえたち》。"), "｜千恵達《ちえたち》。")

    def test_line_reader_helps_with_furigana_only_when_the_dictionary_agrees(self) -> None:
        ocr = LocalOcr(Path("nowhere"))
        ocr._furi = mock.Mock()
        ocr._furi.readings.return_value = ["ゆめむらかなえ"]
        ocr._furi.text.return_value = "夢村叶"
        ocr._strip_reader = lambda: "hayai"
        ocr._line_helper = lambda: mock.Mock(read="helper")
        bare, whole = "夢｜村叶《ゆめむらかなえ》", "｜夢村《ゆめむら》｜叶《かなえ》"
        page = Image.new("RGB", (200, 400), "white")

        def run(seen: dict) -> str:
            with mock.patch.object(ruby, "attach", lambda text, listed, located, closer, places: located()), \
                    mock.patch.object(ruby, "annotate", lambda image, gray, box, text, read: seen[read]):
                return ocr._furigana(page, np.full((400, 200), 255, np.uint8), (80, 50, 110, 350), "夢村叶")

        self.assertEqual(run({"hayai": bare, "helper": whole}), whole)
        self.assertEqual(run({"hayai": whole, "helper": bare}), whole)
        self.assertEqual(run({"hayai": bare, "helper": "｜夢村叶《ゆめ》"}), bare)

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

    def test_dark_ground_with_large_white_letters_and_top_furigana_stays_whole(self) -> None:
        page = np.full((200, 200), 255, np.uint8)
        page[30:130, 30:130] = 20                      # dark box with light border
        page[36:44, 55:95] = 250                       # top furigana
        page[55:118, 42:118] = 250                     # large white lettering pushing interior dark share < 0.55
        self.assertTrue(is_dark_ground(page, (30, 30, 130, 130)))
        self.assertLess((page[30:130, 30:130] < 128).mean(), 0.55)
        tight = tighten_to_ink(page, (30, 30, 130, 130))
        self.assertLessEqual(tight[1], 36)
        self.assertGreaterEqual(tight[3], 118)

    def test_faint_grey_ink_leaves_box_untouched(self) -> None:
        page = np.full((200, 200), 255, np.uint8)
        page[50:150, 80:110] = 155                     # faint/colored ink (< 3.5% under 128)
        tight = tighten_to_ink(page, (70, 40, 120, 160))
        self.assertEqual(tight, (70, 40, 120, 160))

    def test_halftone_beside_normal_black_ink_still_uses_128(self) -> None:
        page = np.full((200, 200), 255, np.uint8)
        page[60:140, 80:110] = 0                       # normal black lettering (>= 3.5% under 128)
        page[60:140, 120:135] = 155                    # adjacent grey halftone that should be ignored
        tight = tighten_to_ink(page, (70, 50, 145, 150))
        self.assertEqual(tight, (80, 60, 110, 140))

    def test_closed_enclosing_box_border_around_text_is_ignored(self) -> None:
        page = np.full((300, 300), 255, np.uint8)
        page[40:44, 40:260] = 0                        # closed rounded/rect box surrounding the detector crop
        page[256:260, 40:260] = 0
        page[40:260, 40:44] = 0
        page[40:260, 256:260] = 0
        page[80:220, 90:210] = 0                       # inner text
        self.assertEqual(tighten_to_ink(page, (70, 65, 230, 235)), (90, 80, 210, 220))


class TestIsDarkGround(unittest.TestCase):
    def test_border_distinguishes_dark_ground_from_light_ground_and_handles_tiny_boxes(self) -> None:
        page = np.full((120, 120), 255, np.uint8)
        page[10:90, 10:90] = 15
        page[22:78, 22:78] = 250                       # interior ~49% dark (>=45%), border dark -> True
        self.assertTrue(is_dark_ground(page, (10, 10, 90, 90)))
        framed = np.full((120, 120), 255, np.uint8)
        framed[10:90, 10:90] = 15
        framed[14:86, 14:86] = 250                     # thick black border around white interior (<45% dark)
        self.assertFalse(is_dark_ground(framed, (10, 10, 90, 90)))
        halo = np.full((120, 120), 15, np.uint8)
        halo[20:100, 20:100] = 250                     # white halo enclosing black strokes inside (>=8% dark)
        halo[35:85, 35:85] = 15
        self.assertFalse(is_dark_ground(halo, (10, 10, 110, 110)))
        light = np.full((100, 100), 255, np.uint8)
        light[30:70, 30:70] = 0
        self.assertFalse(is_dark_ground(light, (10, 10, 90, 90)))
        self.assertFalse(is_dark_ground(page, (10, 10, 10, 10)))
        self.assertFalse(is_dark_ground(page, (0, 0, 2, 2)))


class TestDarkAndHorizontalOcrCrops(unittest.TestCase):
    def _make_ocr(self) -> LocalOcr:
        ocr = LocalOcr()
        ocr._start_furigana = lambda: None
        ocr._furigana_used = lambda: None
        ocr._load_now = lambda: "CPU"
        ocr._retake_card = lambda: None
        ocr.settings = DetectSettings(tighten=False, pad_cap=0.0)
        return ocr

    def test_furigana_horizontal_right_pad_and_dark_invert(self) -> None:
        class StubFuri:
            def __init__(self, orig: list[str], inv: list[str]) -> None:
                self.orig, self.inv = orig, inv
                self.calls: list[tuple[int, bool]] = []

            def readings(self, img: Image.Image) -> list[str]:
                is_inv = float(np.asarray(img).mean()) > 128
                self.calls.append((img.width, is_inv))
                return list(self.inv if is_inv else self.orig)

        ocr = self._make_ocr()
        ocr._read_text = lambda _img: ""
        ocr._furi = StubFuri(["かん"], ["かん"])
        page = Image.new("RGB", (600, 400), (245, 245, 245))
        gray = np.asarray(page.convert("L"), dtype=np.uint8)
        # Wide horizontal block (w=250 > 2.5*h=50): right edge must stop at x2 + 4
        ocr._furigana(page, gray, (50, 100, 300, 150), "漢")
        self.assertEqual(ocr._furi.calls[0], ((300 + 4) - (50 - 6), True))

        # Dark vertical block: orig succeeds -> inverted VLM is NOT called
        dark_page = Image.new("RGB", (600, 400), (20, 20, 20))
        dark_gray = np.asarray(dark_page.convert("L"), dtype=np.uint8)
        ocr._furi = StubFuri(["かん"], ["い"])
        res_orig = ocr._furigana(dark_page, dark_gray, (100, 50, 150, 250), "漢")
        self.assertEqual(res_orig, "｜漢《かん》")
        self.assertEqual(ocr._furi.calls, [((150 + 2 * 6 + 8) - (100 - 6), False)])

        # Dark block where orig returns [] -> falls back to inverted VLM
        ocr._furi = StubFuri([], ["い"])
        res_empty = ocr._furigana(dark_page, dark_gray, (100, 50, 150, 250), "要ら")
        self.assertEqual(res_empty, "｜要《い》ら")
        self.assertTrue(any(inv for _, inv in ocr._furi.calls))

        # Dark block where orig returns unattachable junk -> falls back to inverted VLM
        ocr._furi = StubFuri(["a"], ["い"])
        res_junk = ocr._furigana(dark_page, dark_gray, (100, 50, 150, 250), "要ら")
        self.assertEqual(res_junk, "｜要《い》ら")
        self.assertTrue(any(inv for _, inv in ocr._furi.calls))

    def test_dark_speech_picks_inverted_only_when_strictly_better_or_trailing_dash(self) -> None:
        class StubReader:
            def __init__(self, answers: dict[bool, tuple[str, list[float]]]) -> None:
                self.answers = answers
                self.calls: list[bool] = []

            def read(self, img: Image.Image, _max_tokens: int = 128) -> str:
                return self.read_scored(img, _max_tokens)[0]

            def read_scored(self, img: Image.Image, _max_tokens: int = 128) -> tuple[str, list[float]]:
                is_inv = float(np.asarray(img).mean()) > 128
                self.calls.append(is_inv)
                return self.answers[is_inv]

        ocr = self._make_ocr()
        ocr.furigana = False
        arr = np.full((120, 120, 3), 20, dtype=np.uint8)
        arr[40:80, 40:80] = 250                        # bright white text on dark background (p95=250)
        page = Image.fromarray(arr)
        gray = np.asarray(page.convert("L"), dtype=np.uint8)

        # 1. Both mean and min improve -> pick inverted
        ocr._reader = StubReader({False: ("江垣沼沼", [0.9, 0.25]), True: ("江垣沼", [0.92, 0.82])})
        self.assertEqual(ocr._read_speech(page, gray, (0, 0, 120, 120)), "江垣沼")

        # 2. Inverted drops min -> keep original
        ocr._reader = StubReader({False: ("迷惑代表", [0.85, 0.30]), True: ("不思議代表", [0.86, 0.15])})
        self.assertEqual(ocr._read_speech(page, gray, (0, 0, 120, 120)), "迷惑代表")

        # 3. Inverted extends original cleanly with trailing em-dashes -> pick inverted
        ocr._reader = StubReader({False: ("ギャルだ", [0.95, 0.92]), True: ("ギャルだ——", [0.96, 0.95, 0.17])})
        self.assertEqual(ocr._read_speech(page, gray, (0, 0, 120, 120)), "ギャルだ——")

        # 4. Low-contrast colored text on dark (p95=150 < 200) -> does not run inverted check
        dim = np.full((120, 120, 3), 20, dtype=np.uint8)
        dim[40:80, 40:80] = 150
        dim_page = Image.fromarray(dim)
        dim_gray = np.asarray(dim_page.convert("L"), dtype=np.uint8)
        reader = StubReader({False: ("童貞", [0.8, 0.6]), True: ("重貞", [0.95, 0.95])})
        ocr._reader = reader
        self.assertEqual(ocr._read_speech(dim_page, dim_gray, (0, 0, 120, 120)), "童貞")
        self.assertEqual(reader.calls, [False])

        # 5. Shaded manual crop (<45% dark overall, dark border) rescues 3+ char stammer
        shade = np.full((80, 200, 3), 20, dtype=np.uint8)
        shade[6:74, 15:185] = 90                         # dark grey shaded interior (~85 orig vs ~170 inverted)
        shade[20:60, 30:60] = 250
        shade_page = Image.fromarray(shade)
        shade_gray = np.asarray(shade_page.convert("L"), dtype=np.uint8)
        ocr._reader = StubReader({False: ("ブブブブ", [0.9, 0.5, 0.5, 0.23]), True: ("ブス", [0.55, 0.48])})
        self.assertEqual(ocr._read_speech(shade_page, shade_gray, (0, 0, 200, 80), require_dark_patch=False), "ブス")

    def test_looping_dark_bordered_crop_recovers_via_invert_fallback(self) -> None:
        ocr = self._make_ocr()
        ocr.furigana = False
        arr = np.full((80, 200, 3), 20, dtype=np.uint8)
        arr[6:74, 15:185] = 180                        # grey interior (<45% dark overall), dark border >= 45%
        arr[20:60, 30:60] = 250
        crop = Image.fromarray(arr)
        ocr._read_text = lambda img: "ブス" if float(np.asarray(img).mean()) < 120 else "ブ" * 16
        self.assertEqual(ocr._read_checked(crop), "ブス")

    def test_looping_dense_multicolumn_crop_recovers_via_column_split_without_furigana(self) -> None:
        ocr = self._make_ocr()
        ocr.furigana = False
        page = np.full((220, 420, 3), 255, dtype=np.uint8)
        for idx in range(8):                                        # 8 vertical text columns >= 6
            x = 340 - idx * 38
            for y in range(30, 180, 28):
                page[y:y + 20, x:x + 18] = 20
        crop = Image.fromarray(page)
        seen_widths: list[int] = []

        def fake_read(img: Image.Image) -> str:
            seen_widths.append(img.width)
            if img.width >= 250:
                return "ロ" * 20                                    # unsplit block makes hayai loop
            return "前半の文。" if len(seen_widths) == 2 else "後半の文。"

        ocr._read_text = fake_read
        self.assertEqual(ocr._read_checked(crop), "前半の文。後半の文。")
        self.assertEqual(len(seen_widths), 3)

    def test_multiline_horizontal_block_is_not_split_vertically_by_column_fallback(self) -> None:
        ocr = self._make_ocr()
        ocr.furigana = False
        page = np.full((200, 400, 3), 255, dtype=np.uint8)
        for row_y in (30, 85, 140):                              # 3 horizontal text rows separated by wide gaps
            for col_x in range(25, 360, 42):
                page[row_y:row_y + 24, col_x:col_x + 24] = 20
        crop = Image.fromarray(page)
        seen_sizes: list[int] = []

        def fake_read(img: Image.Image) -> str:
            seen_sizes.append(img.width)
            if img.width == 400:
                return "ロ" * 20
            return "上の行 下の行" if img.width in (280, 560) else "WRONG_SPLIT"

        ocr._read_text = fake_read
        self.assertEqual(ocr._read_checked(crop), "上の行 下の行")
        self.assertEqual(seen_sizes, [400, 280])

    def test_dense_eight_column_speech_block_splits_proactively_even_without_looping(self) -> None:
        ocr = self._make_ocr()
        ocr.furigana = False
        page = np.full((220, 420, 3), 255, dtype=np.uint8)
        for idx in range(8):                                        # 8 vertical text columns >= 8
            x = 340 - idx * 38
            for y in range(30, 180, 28):
                page[y:y + 20, x:x + 18] = 20
        crop = Image.fromarray(page)
        gray = np.asarray(crop.convert("L"), dtype=np.uint8)
        seen_widths: list[int] = []

        def fake_read(img: Image.Image) -> str:
            seen_widths.append(img.width)
            if img.width >= 250:
                return "誤読の文字化け"                              # non-looping corrupted text
            return "前半。" if len(seen_widths) == 1 else "後半。"

        ocr._read_text = fake_read
        self.assertEqual(ocr._read_speech(crop, gray, (0, 0, 420, 220)), "前半。後半。")
        self.assertEqual(len(seen_widths), 2)

    def test_intruding_smaller_speech_box_is_masked_for_larger_box_only(self) -> None:
        # 1. Light ground: small box (30x15, area 450 <= 0.35 * 10000) overlaps 62% (< NESTED_SHARE) of big itself,
        # so drop_nested keeps both, while big's contact_padded crop covers 93% (>= NESTED_SHARE = 0.8) of small.
        big = (10, 10, 110, 110)
        small = (90, 96, 120, 111)
        ocr = self._make_ocr()
        ocr.sfx = False
        ocr.furigana = True
        ocr.settings = DetectSettings(tighten=False, pad_cap=0.35)
        ocr._detect = lambda img: ([(*big, 0.9), (*small, 0.9)], [], [])
        seen_speech: list[tuple[tuple, float]] = []
        seen_furi: list[tuple[tuple, float]] = []

        def fake_speech(crop: Image.Image, gray: np.ndarray, box: tuple, **_kw) -> str:
            patch = np.asarray(crop.convert("L"))
            # For big, crop_box starts at (0, 0); for small, contact_padded covers small itself inside crop
            region = patch[96:110, 90:120] if box == big else np.array([[patch.min()]])
            seen_speech.append((box, float(region.mean())))
            return "big" if box == big else "small"

        def fake_furi(img: Image.Image, gray: np.ndarray, box: tuple, text: str) -> str:
            seen_furi.append((box, float(gray[96:110, 90:120].mean())))
            return text

        ocr._read_speech = fake_speech
        ocr._furigana = fake_furi

        page_arr = np.full((150, 150, 3), 255, dtype=np.uint8)
        page_arr[96:111, 90:120] = 0                    # black ink inside small box
        try:
            ocr._read_blocks(Image.fromarray(page_arr))
        finally:
            if ocr._pool:
                ocr._pool.shutdown(wait=True)

        speech_map = dict(seen_speech)
        furi_map = dict(seen_furi)
        self.assertEqual(speech_map[big], 255.0)
        self.assertEqual(furi_map[big], 255.0)
        self.assertEqual(speech_map[small], 0.0)
        self.assertEqual(furi_map[small], 0.0)

        # 2. Dark ground masks the intruding small box with black (0)
        dark_arr = np.full((150, 150, 3), 20, dtype=np.uint8)
        dark_arr[96:111, 90:120] = 250                  # white ink inside small box
        seen_speech.clear()
        seen_furi.clear()
        ocr._pool = None
        try:
            ocr._read_blocks(Image.fromarray(dark_arr))
        finally:
            if ocr._pool:
                ocr._pool.shutdown(wait=True)
        self.assertEqual(dict(seen_speech)[big], 0.0)
        self.assertEqual(dict(seen_furi)[big], 0.0)

        # 3. Partial overlap (10*14/450 = 31% < NESTED_SHARE = 0.8) is NOT masked out
        edge_small = (100, 96, 130, 111)
        page_arr.fill(255)
        page_arr[96:111, 100:130] = 0
        ocr._detect = lambda img: ([(*big, 0.9), (*edge_small, 0.9)], [], [])
        seen_speech.clear()
        seen_furi.clear()
        ocr._pool = None
        ocr.settings = DetectSettings(tighten=False, pad_cap=0.05)   # contact_padded stops right at 110 -> crop (5, 5, 110, 110)
        try:
            ocr._read_blocks(Image.fromarray(page_arr))
        finally:
            if ocr._pool:
                ocr._pool.shutdown(wait=True)
        # patch[96:105, 95:110] stays unmasked (black ink = 0), so mean over [96:105, 90:110] is ~64 < 200
        self.assertLess(dict(seen_speech)[big], 200.0)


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


class TestDarkOgkaluRescue(unittest.TestCase):
    def test_rescues_dark_ground_japanese_candidate_and_drops_punctuation_or_light_ones(self) -> None:
        page = np.full((240, 420), 255, np.uint8)
        page[40:120, 40:160] = 0
        page[74:86, 65:135] = 255                                  # white lettering inside dark panel (x=40..160)
        page[40:120, 200:320] = 0
        page[74:86, 225:295] = 255                                 # second dark candidate returning punctuation
        image = Image.fromarray(page).convert("RGB")

        ocr = LocalOcr()
        ocr._reader = object()
        used = DetectSettings()                                     # yolo+ogkalu, conf=0.35, conf2=0.45
        sub_dark_jp = (55.0, 55.0, 145.0, 105.0, 0.38, 0)
        sub_dark_dots = (215.0, 55.0, 305.0, 105.0, 0.34, 0)
        sub_light = (55.0, 155.0, 145.0, 205.0, 0.39, 0)
        taken: list[tuple] = []

        patch_calls = 0

        def fake_other(name, patch, floor, s):
            nonlocal patch_calls
            patch_calls += 1
            return [(20.0, 20.0, 120.0, 75.0, 0.81, 0)]

        texts = iter(["ない", "..."])
        ocr._other = fake_other
        ocr._read_text = lambda crop: next(texts)
        ocr._moji_detector = lambda: None
        try:
            rescued = ocr._rescue_dark_ogkalu(image, [sub_dark_jp, sub_dark_dots, sub_light], taken, used)
        finally:
            if ocr._pool:
                ocr._pool.shutdown(wait=True)

        self.assertEqual(patch_calls, 2)
        self.assertEqual(len(rescued), 1)
        self.assertGreater(rescued[0][4], used.conf)
        self.assertEqual(rescued[0][5], 0)

    def test_rejects_oversized_patch_box_overlap_with_neighbour_and_looped_ocr(self) -> None:
        page = np.full((240, 420), 255, np.uint8)
        page[40:120, 40:160] = 0
        page[74:86, 65:135] = 255
        page[40:120, 200:320] = 0
        page[74:86, 225:295] = 255
        image = Image.fromarray(page).convert("RGB")

        ocr = LocalOcr()
        ocr._reader = object()
        used = DetectSettings()
        sub_huge = (55.0, 55.0, 145.0, 105.0, 0.38, 0)
        sub_loop = (215.0, 55.0, 305.0, 105.0, 0.38, 0)

        responses = [
            [(0.0, 0.0, 170.0, 130.0, 0.90, 0)],                      # huge whole-patch box (area >> cand)
            [(40.0, 40.0, 130.0, 90.0, 0.85, 0)],                      # tight match, but OCR loops
        ]
        ocr._other = lambda *a: responses.pop(0)
        ocr._read_text = lambda crop: "あ" * 16
        try:
            rescued = ocr._rescue_dark_ogkalu(image, [sub_huge, sub_loop], [], used)
        finally:
            if ocr._pool:
                ocr._pool.shutdown(wait=True)
        self.assertEqual(rescued, [])

    def test_rescues_light_ground_japanese_candidate_and_filters_low_confidence_or_sfx(self) -> None:
        page = np.full((340, 420), 255, np.uint8)
        page[50:110, 50:150] = 20                                  # black text on white background -> light ground
        page[50:110, 210:310] = 20
        page[170:290, 40:160] = 0
        page[200:250, 60:140] = 255                                 # dark ground (handled by dark rescue, not light)
        page[170:230, 210:310] = 20
        image = Image.fromarray(page).convert("RGB")

        ocr = LocalOcr()
        ocr._reader = object()
        used = DetectSettings()
        sub_light_ok = (55.0, 55.0, 145.0, 105.0, 0.38, 0)
        sub_below_floor = (55.0, 55.0, 145.0, 105.0, 0.33, 0)
        sub_low_prob = (215.0, 55.0, 305.0, 105.0, 0.41, 0)
        sub_dark = (55.0, 195.0, 145.0, 255.0, 0.39, 0)
        sub_sfx_overlap = (215.0, 175.0, 305.0, 225.0, 0.40, 0)
        taken = [(210.0, 170.0, 310.0, 230.0, 0.70, 1)]           # existing SFX box blocks overlapping light rescue

        ocr._other = lambda *_a: [(25.0, 25.0, 125.0, 80.0, 0.56, 0)]
        scored = iter([("蒼星ミ", [0.85, 0.80, 0.78]), ("而全謝徒", [0.20, 0.20, 0.20, 0.20])])
        ocr._read_scored = lambda _crop: next(scored)
        ocr._moji_detector = lambda: None
        rescued = ocr._rescue_light_ogkalu(
            image, [sub_light_ok, sub_below_floor, sub_low_prob, sub_dark, sub_sfx_overlap], taken, used,
        )
        self.assertEqual(len(rescued), 1)
        self.assertGreater(rescued[0][4], used.conf)
        self.assertEqual(rescued[0][5], 0)

    def test_rescued_box_takes_the_tighter_frame_read_most_surely(self) -> None:
        class Moji:
            def detect(self, _image: Image.Image, _floor: float) -> list[tuple]:
                return [(110, 60, 200, 100, 0.9, 0), (110, 60, 240, 100, 0.5, 0), (0, 0, 380, 300, 0.4, 0)]

        ocr = LocalOcr()
        ocr._moji_detector = Moji
        reads = {90: ("すぐ", 0.99), 130: ("すぐ戻る!", 0.8), 138: ("すぐ戻る!", 0.9)}   # by width: a part, all, all
        ocr._read_scored = lambda crop: (lambda t: (t[0], [t[1]]))(reads.get(crop.width, ("すぐ戻る!", 0.5)))
        loose = (100, 40, 300, 140)
        fit = ocr._fitted(Image.new("RGB", (400, 300)), loose, loose, "すぐ戻る!", [], False)
        self.assertEqual(fit, (110, 60, 240, 100))

    def test_leaning_block_is_read_column_by_column(self) -> None:
        from mofu.core.detectors import leaning_column

        right = [[178, 75], [237, 367], [204, 373], [145, 82]]          # corners as the line finder gives them
        left = [[164, 366], [133, 214], [153, 210], [183, 363]]
        self.assertEqual(leaning_column(right), [(145, 82), (178, 75), (237, 367), (204, 373)])
        self.assertIsNone(leaning_column([[100, 50], [130, 50], [130, 300], [100, 300]]))          # upright
        self.assertIsNone(leaning_column([[100, 50], [300, 80], [295, 110], [95, 80]]))            # a line across

        ocr = LocalOcr()
        ocr._row_quads = {}
        page = Image.new("RGB", (400, 500))
        reads = {right[0][0]: ("初・熱愛スクープ!", 0.98), left[1][0]: ("「極秘お泊まりデート」", 0.93)}
        ocr._line_crop = lambda _page, corners: reads[178 if corners[1][0] == 178 else 133]
        ocr._read_scored = lambda line: (line[0], [line[1]])
        quads = [(left, 0.9, 0), (right, 0.9, 0)]
        found = [["スクープ!「婚姻お泊まりデート」", (125, 199, 235, 383), False]]
        ocr._read_leaning(page, quads, found)
        self.assertEqual(found, [("初・熱愛スクープ!「極秘お泊まりデート」", (125, 75, 237, 383), False)])

        reads[133] = ("「極秘お泊まりデート」", 0.6)                     # one column is not sure: left as it was
        found = [["スクープ!「婚姻お泊まりデート」", (125, 199, 235, 383), False]]
        ocr._read_leaning(page, quads, found)
        self.assertEqual(found[0][0], "スクープ!「婚姻お泊まりデート」")

    def test_doubtful_block_is_read_again_closer(self) -> None:
        ocr = LocalOcr()
        said = {(200, 300): ("私はきらちゃん派", [0.9, 0.4]), (116, 216): ("私はきららちゃん派", [0.9, 0.9]),
                (128, 228): ("私はきららちゃん派", [0.9, 0.8])}
        ocr._read_scored = lambda picture: said.get(picture.size, ("近い\u3099!!", [0.9]))
        crop, inner = Image.new("RGB", (200, 300)), (50, 50, 150, 250)
        self.assertEqual(ocr._read_sure(crop, inner), "私はきららちゃん派")
        said[(128, 228)] = ("私はきらちゃん派", [0.9, 0.8])                # the closer reads do not agree
        self.assertEqual(ocr._read_sure(crop, inner), "私はきらちゃん派")
        said[(128, 228)] = said[(116, 216)] = ("私はきら", [0.9, 0.9])     # they lost letters
        self.assertEqual(ocr._read_sure(crop, inner), "私はきらちゃん派")
        said[(200, 300)] = ("私はきらちゃん派", [0.9, 0.7])                # sure enough: not asked again
        self.assertEqual(ocr._read_sure(crop, inner), "私はきらちゃん派")
        # surer on the whole, though now another character is the doubtful one
        said[(200, 300)] = ("さん...と", [0.9, 0.4])                        # dots at the edge, cut off up close
        said[(128, 228)] = said[(116, 216)] = ("さんっと", [0.9, 0.9])
        self.assertEqual(ocr._read_sure(crop, inner), "さん...と")
        said.update({(200, 300): ("恋ど呼ぶ", [0.9, 0.47, 0.9]), (116, 216): ("恋と呼ぶ", [0.95, 0.99, 0.4]),
                     (128, 228): ("恋と呼ぶ", [0.95, 0.99, 0.4])})
        self.assertEqual(ocr._read_sure(crop, inner), "恋と呼ぶ")
        said[(116, 216)] = said[(128, 228)] = ("恋と呼ぶ", [0.7, 0.46, 0.6])    # surer in neither way
        self.assertEqual(ocr._read_sure(crop, inner), "恋ど呼ぶ")

    def test_labels_of_a_map_are_read_one_by_one(self) -> None:
        lines = [(98, 1025, 204, 1060), (232, 1028, 267, 1057), (257, 1029, 309, 1058), (144, 1063, 262, 1105),
                 (309, 1068, 391, 1111), (289, 1082, 303, 1093), (236, 1116, 350, 1160)]
        self.assertEqual(LocalOcr._scattered_labels(lines, (102, 1030, 387, 1155)), [
            (232, 1028, 309, 1058), (98, 1025, 204, 1060), (309, 1068, 391, 1111), (144, 1063, 262, 1105), (236, 1116, 350, 1160)])
        table = [(x, y, x + 80, y + 30) for y in (100, 140, 180) for x in (100, 240, 380)]
        self.assertEqual(LocalOcr._scattered_labels(table, (95, 95, 465, 215)), [])
        paragraph = [(100, 100 + 40 * k, 480, 130 + 40 * k) for k in range(4)]
        self.assertEqual(LocalOcr._scattered_labels(paragraph, (95, 95, 485, 255)), [])

    def test_rescued_label_takes_its_turn_and_effect_stays(self) -> None:
        ocr = LocalOcr()
        label, bang, first, last = (650, 466, 710, 487), (100, 800, 200, 900), (780, 345, 860, 560), (100, 600, 160, 700)
        ocr._seen_first = [(*label, 0.21, 0), (*bang, 0.1, 0), (*bang, 0.4, 1)]
        found = [["右", first, False], ["左", last, False], ("制圧", label, True), ("ドン", bang, True)]
        ocr._place_labels(found, lambda new: [first, *new, last])
        self.assertEqual([(e[0], e[2]) for e in found], [("右", False), ("制圧", False), ("左", False), ("ドン", True)])

        unread = (720, 400, 770, 460)                              # the box just before it gave no text
        found = [["右", first, False], ["左", last, False], ("制圧", label, True)]
        ocr._place_labels(found, lambda new: [first, unread, *new, last])
        self.assertEqual([e[0] for e in found], ["右", "制圧", "左"])

    def test_stray_voicing_mark_goes_when_no_closer_read_has_it(self) -> None:
        ocr = LocalOcr()
        said = {(200, 300): ("近い\u3099!!", [0.9]), (100, 200): ("近い!!", [0.9]), (92, 192): ("近い!!", [0.9])}
        ocr._read_scored = lambda picture: said.get(picture.size, ("近い\u3099!!", [0.9]))
        crop, inner = Image.new("RGB", (200, 300)), (50, 50, 150, 250)
        self.assertEqual(ocr._read_sure(crop, inner), "近い!!")
        said[(100, 200)] = ("近い\u3099!!", [0.9])
        self.assertEqual(ocr._read_sure(crop, inner), "近い\u3099!!")

    def test_stray_voicing_mark_goes_when_other_sizes_miss_it(self) -> None:
        ocr, crop, inner = LocalOcr(), Image.new("RGB", (200, 300)), (50, 50, 150, 250)
        ocr.furigana = False
        for sizes, kept in (({(100, 200)}, False), ({(100, 200), (150, 300)}, True)):       # at one size of six, at two
            with self.subTest(sizes=sizes):
                ocr._read_scored = lambda picture, sizes=sizes: (
                    "お\u3099う!!" if picture.size in {(200, 300), *sizes} else "おう!!", [0.9])
                self.assertEqual(ocr._read_sure(crop, inner), "お\u3099う!!" if kept else "おう!!")

    def test_small_tsu_taken_for_a_voicing_mark(self) -> None:
        ocr, page, box = LocalOcr(), Image.new("RGB", (100, 200)), (20, 20, 60, 180)
        for vlm, once, kept in (("はいッ!!", "はいッ!!", "はいッ!!"), ("はいッ!!", "はい\u3099!!", "はい\u3099!!"),
                                ("はい!!", "はいッ!!", "はい\u3099!!")):        # both must see it
            with self.subTest(vlm=vlm, once=once):
                ocr._vlm_text = lambda picture, vlm=vlm: vlm
                ocr._read_scored = lambda picture, once=once: (once if picture.size == (56, 176) else "はい\u3099!!", [0.9])
                self.assertEqual(ocr._without_false_mark(page, box, "はい\u3099!!"), kept)

    def test_vowel_of_a_cry_is_small_when_all_but_one_look_see_it_so(self) -> None:
        for text, looks, second, kept in (("はあ...", ("はぁン", "はあ", "はぁ", "はぁ"), "はぁ...", "はぁ..."),
                                          ("ハア〜", ("ハァン", "ハア〜", "ハァ〜", "ハァ〜"), "ハアて", "ハア〜"),
                                          ("うう〜", ("うぅ〜",) * 4, "うう~", "うぅ〜"),
                                          ("うるせえ", ("うるせえ", "うるせえ", "うるせぇ", "うるせぇ"), "うるせぇ", "うるせえ"),
                                          ("ハア〜", ("て", "ハァ", "ハァ", "ヘァ"), "ハァ", "ハア〜"), ("見えるなあ", (), "", "見えるなあ")):
            with self.subTest(text=text, looks=looks):
                self.assertEqual(cry_vowels_small(text, [lambda look=look: look for look in looks], lambda second=second: second), kept)

    def test_mark_that_was_a_whole_letter_becomes_that_letter(self) -> None:
        ocr = LocalOcr()
        ocr._read_scored = lambda picture: ("あぜひ", [0.9])
        self.assertEqual(ocr._without_false_mark(Image.new("RGB", (100, 200)), (20, 20, 60, 180), "あ\u3099ひ"), "あぜひ")

    def test_two_cries_beside_each_other_are_two(self) -> None:
        ocr, page, box = LocalOcr(), Image.new("RGB", (200, 200), "white"), (50, 50, 110, 150)
        ocr._row_quads, ocr._moji_seen, ocr._seen_first = {}, [], []
        right, left = [(80, 20), (120, 20), (120, 180), (80, 180)], [(20, 30), (60, 30), (60, 200), (20, 200)]
        for said, parted in ((["なんちゃってー♥", "あはははー♥"], True), (["なんちゃって", "あはははー♥"], False)):
            seen = iter(said)
            ocr._read_text = lambda _, seen=seen: next(seen)
            with (mock.patch.object(ocr, "_ppocr_detector", return_value=mock.Mock(detect_quads=lambda _: [(left, 1), (right, 1)])),
                  mock.patch.object(ocr, "_moji_detector", return_value=mock.Mock())):     # present or not on this computer
                out = ocr._part_cries(page, [("なんちゃって!あははー♪", box, False)], None)
            self.assertEqual([e[0] for e in out], said if parted else ["なんちゃって!あははー♪"])
        ocr._moji_seen = [(*box, 0.9, "bubble")]                       # in a balloon they stay one
        with mock.patch.object(ocr, "_ppocr_detector", return_value=mock.Mock(detect_quads=self.fail)):
            self.assertEqual(len(ocr._part_cries(page, [("なんちゃって!あははー♪", box, False)], None)), 1)

    def test_without_moji_only_leaning_cries_are_parted(self) -> None:
        ocr, page, box = LocalOcr(), Image.new("RGB", (200, 200), "white"), (50, 50, 110, 150)
        ocr._row_quads, ocr._moji_seen, ocr._seen_first = {}, [], []
        upright = [[(80, 20), (120, 20), (120, 180), (80, 180)], [(20, 30), (76, 30), (76, 200), (20, 200)]]
        leaning = [[(80, 20), (120, 20), (90, 180), (50, 180)], [(40, 30), (80, 30), (50, 200), (10, 200)]]
        for quads, parts in ((upright, 1), (leaning, 2)):
            seen = iter(["なんちゃってー♥", "あはははー♥"])
            ocr._read_text = lambda _, seen=seen: next(seen)
            lines = mock.Mock(detect_quads=lambda _, quads=quads: [(q, 1) for q in quads])
            with mock.patch.object(ocr, "_ppocr_detector", return_value=lines), mock.patch.object(ocr, "_moji_detector", return_value=None):
                self.assertEqual(len(ocr._part_cries(page, [("なんちゃって!あははー♪", box, False)], None)), parts)

    def test_without_the_line_reader_the_vlm_can_keep_the_first_reading(self) -> None:
        ocr, crop, inner = LocalOcr(), Image.new("RGB", (200, 300)), (50, 50, 150, 250)
        ocr.furigana = True
        ocr._read_scored = lambda picture: ("空き枠がある", [0.9, 0.57]) if picture.size == (200, 300) else ("空き梓がある", [0.9, 0.9])
        for theirs, kept in (("空き枠がある", "空き枠がある"), ("空き梓がある", "空き梓がある"), ("空きがある", "空き梓がある")):
            ocr._vlm_text = lambda _, theirs=theirs: theirs
            with mock.patch.object(ocr, "_line_helper", return_value=None):
                self.assertEqual(ocr._read_sure(crop, inner), kept)
        ocr._read_scored = lambda picture: ("ー...あれ?", [0.9, 0.5]) if picture.size == (200, 300) else ("――...あれ?", [0.9, 0.9])
        ocr._vlm_text = lambda _: "ー...あれ?"
        with mock.patch.object(ocr, "_line_helper", return_value=None):
            self.assertEqual(ocr._read_sure(crop, inner), "――...あれ?")

    def test_repeated_word_is_read_column_by_column(self) -> None:
        ocr, page, box = LocalOcr(), Image.new("RGB", (200, 300), "white"), (40, 40, 160, 260)
        ImageDraw.Draw(page).rectangle((100, 50, 130, 240), fill="black")
        ImageDraw.Draw(page).rectangle((50, 50, 80, 240), fill="black")
        ocr._row_quads, ocr.furigana = {}, False
        lost, found = "ズルい" * 9, [("ズルい" * 9, box, False), ("ズルいぞ", box, False)]
        columns = [((100, 50, 130, 240), page.crop((95, 45, 135, 245))), ((50, 50, 80, 240), page.crop((45, 45, 85, 245)))]
        for looks, text in ((["ズルい" * 5] * 6 + ["ズルい" * 3 + "ズルーい!!"] * 6, "ズルい" * 8 + "ズルーい!!"),
                            (["ズルい" * 5] * 6 + ["ア", "イ", "ウ", "エ", "オ", "カ"], lost)):        # one column in doubt: left as it was
            said = iter(looks)
            look = lambda *_, said=said: next(said)  # noqa: E731
            with (ThreadPoolExecutor(1) as pool, mock.patch.object(ocr, "_lines_alone", return_value=columns),
                  mock.patch.object(ocr, "_vlm_text", look), mock.patch.object(ocr, "_third_reading", look)):
                ocr._read_text = look
                out = ocr._repeated_by_columns(page, np.asarray(page.convert("L")), found, pool)
            self.assertEqual([e[0] for e in out], [text, "ズルいぞ"])

    def test_drawn_out_cry_is_as_long_as_two_readers_count(self) -> None:
        from mofu.core.reading_checks import counted
        self.assertEqual(counted("やれエエエエエ!!", "やれェエエエ!!", lambda: "やれェエエエ!!"), "やれエエエエ!!")
        self.assertEqual(counted("カアアアア", "カァァァァァ", lambda: "カァァァァァ"), "カアアアアア")
        self.assertEqual(counted("ええええええ", "えええええ", lambda: "ええええ"), "ええええええ")       # they do not agree
        self.assertEqual(counted("いいえ", "いえ", self.fail), "いいえ")                             # no cry

    def test_a_line_made_level_puts_leaning_letters_right(self) -> None:
        from mofu.core.reading_checks import made_level
        wrong, right = "フミコミで", "コミコミで"
        looks = [(wrong, wrong, wrong), (right, right, wrong), (right, right, right)]
        self.assertEqual(made_level("フミコミでヨロシクー!!", looks), "コミコミでヨロシクー!!")
        self.assertEqual(made_level("早で女ェ!!オマエやれよ!", [("早乙女ェ!!", "早で女ェ!!", "早乙女ェ!!")] * 2),
                         "早乙女ェ!!オマエやれよ!")
        self.assertEqual(made_level("その声タマゴ", [("その上に", "その上に", "その上た"), ("その声", "そのた", "そのた")]), "その上にタマゴ")
        self.assertEqual(made_level("フミコミで", [(right, wrong, wrong)] * 4), "フミコミで")                  # nobody agrees
        self.assertEqual(made_level("フミコミで", [(wrong,) * 3, (right,) * 3]), "フミコミで")                 # as often as not
        self.assertEqual(made_level("ガチャン", [("カチャン", "カチャン", "ガチャン")] * 3), "ガチャン")          # a voicing mark alone
        self.assertEqual(made_level("カラーン", [("カラー", "カラー", "カラーン")] * 3), "カラーン")              # a letter lost

    def test_a_laugh_is_not_read_again_letter_by_letter(self) -> None:
        ocr = LocalOcr()
        ocr._row_quads = {}
        lines = mock.Mock(detect_quads=lambda _: self.fail("cut into lines"))
        ocr._reader = mock.Mock(read_lettered=lambda *_: ("はははは", [0.5] * 4))
        with (mock.patch.object(ocr, "_line_helper", return_value=mock.Mock()), mock.patch.object(ocr, "_ppocr_detector", return_value=lines)):
            self.assertEqual(ocr._made_level(Image.new("RGB", (200, 300)), ("はははは", (20, 20, 80, 200), True), None), "はははは")

    def test_a_level_line_read_surely_is_still_seen_with_its_slant_taken_out(self) -> None:
        ocr, wrong, right = LocalOcr(), "フミコミで", "コミコミで"
        ocr._row_quads, reads = {}, iter([wrong, right, right, right])
        column = [(20, 20), (60, 20), (60, 300), (20, 300)]
        ocr._reader = mock.Mock(read_lettered=lambda *_: (wrong, [0.5] * 5), read_scored=lambda *_: (next(reads), [0.9] * 5),
                                read=lambda *_: next(reads))
        with (ThreadPoolExecutor(1) as pool, mock.patch.object(ocr, "_line_helper", return_value=mock.Mock(read=lambda _: right)),
              mock.patch.object(ocr, "_ppocr_detector", return_value=mock.Mock(detect_quads=lambda _: [(column, 1.0)])),
              mock.patch.object(ocr, "_vlm_text", return_value=right)):
            self.assertEqual(ocr._made_level(Image.new("RGB", (100, 300), "white"), (wrong, (10, 10, 40, 150), False), pool), right)

    def test_a_sign_only_the_line_reader_knows(self) -> None:
        from mofu.core.reading_checks import sign_before
        text = "難儀な恋が、幕を開ける。"
        self.assertEqual(sign_before(text, ["⛋難儀"] * 4 + ["◇難儀"] * 2 + ["難儀な"] * 3), "⛋")
        self.assertEqual(sign_before(text, ["⛋難儀"] * 3 + ["難儀な"] * 3), "")
        self.assertEqual(sign_before(text, ["♡難儀"] * 6), "")
        self.assertEqual(sign_before(text, ["© SQUARE ENIX"] * 6), "")

    def test_box_gives_up_the_pattern_beside_its_furigana(self) -> None:
        ocr, page, box = LocalOcr(), Image.new("RGB", (300, 400), "white"), (100, 80, 190, 330)
        ocr._row_quads = {}
        column = [(20, 60), (100, 60), (100, 380), (20, 380)]                              # at twice the size, from (90, 70)
        lines = mock.Mock(detect_quads=lambda _: [(column, 1.0)])
        for text, tight in (("｜七月《ななつき》を", (100, 97, 167, 263)), ("｜七月《ななつき》――", (100, 80, 167, 330)), ("別の話だ《べつ》", box)):
            helper = mock.Mock(read=lambda _: "七月を")
            with (ThreadPoolExecutor(1) as pool, mock.patch.object(ocr, "_line_helper", return_value=helper),
                  mock.patch.object(ocr, "_ppocr_detector", return_value=lines), mock.patch("mofu.core.ruby.alone_says", lambda t, *_: t)):
                self.assertEqual(ocr._furigana_alone(page, (text, box, False), pool), (text, tight, False))

    def test_furigana_printed_over_the_kana_of_a_word_too(self) -> None:
        """A column of letters 40 high from (100, 100), its small print drawn where the reading stands."""
        def beside(marked: str, letters: int, print_at: list[tuple[int, int]], said: str = "") -> str:
            ocr, page = LocalOcr(), Image.new("RGB", (300, 500), "white")
            ocr._row_quads, draw = {}, ImageDraw.Draw(page)
            for top, bottom in print_at:
                draw.rectangle((144, top, 156, bottom), fill="black")
            plain = ruby.MARKED.sub(r"\1", marked)
            column = (100, 100, 140, 100 + 40 * letters)
            with (ThreadPoolExecutor(1) as pool, mock.patch.object(ocr, "_line_helper", return_value=mock.Mock(read=lambda _: said)),
                  mock.patch.object(ocr, "_ppocr_detector", return_value=mock.Mock()), mock.patch.object(ocr, "_vlm_text", return_value=said),
                  mock.patch.object(ocr, "_read_text", return_value=""),
                  mock.patch.object(ocr, "_columns_seen", return_value=([column], [list(range(len(plain)))], [column]))):
                return ocr._furigana_beside(page, (marked, (98, 98, 160, 102 + 40 * letters), False), pool)[0]

        self.assertEqual(beside("お｜辞儀《カーテシー》を", 4, [(110, 120), (134, 144), (158, 168), (182, 192), (206, 214)]), "｜お辞儀《カーテシー》を")
        self.assertEqual(beside("｜荷物運《ポーター》びを", 5, [(112, 122), (150, 160), (188, 198), (230, 242)]), "｜荷物運び《ポーター》を")
        self.assertEqual(beside("お｜辞儀《カーテシー》を", 4, [(142, 152), (164, 174), (186, 196), (206, 214)]), "お｜辞儀《カーテシー》を")
        # set close it only hangs over the kana
        self.assertEqual(beside("お｜辞儀《カーテシー》を", 4, [(112, 210)]), "お｜辞儀《カーテシー》を")
        # a space before the word moves its print down, and the next word's begins a little high
        self.assertEqual(beside("所詮｜暮明《クラガリ》という", 7, [(196, 206), (216, 226), (236, 246), (256, 270)]), "所詮｜暮明《クラガリ》という")
        self.assertEqual(beside("これが｜暮明《クラガリ》の｜本性《ほんしょう》だ", 9, [(224, 234), (244, 254), (264, 274), (284, 294), (332, 418)]),
                         "これが｜暮明《クラガリ》の｜本性《ほんしょう》だ")
        # the reading of the word before hangs down over the kana between
        self.assertEqual(beside("｜問《クエスチョン》いを｜答《アンサー》に", 5, [(100, 172), (206, 262)]), "｜問《クエスチョン》いを｜答《アンサー》に")
        self.assertEqual(beside("引きこもり｜側《がわ》か", 7, [(125, 145), (185, 205), (250, 270), (300, 338)], "こっち"),
                         "｜引きこもり《こっち》｜側《がわ》か")
        self.assertEqual(beside("｜目《め》を付け", 4, [(110, 128), (190, 208)], "っ"), "｜目《め》を｜付《つ》け")
        self.assertEqual(beside("｜目《め》を付け", 4, [(110, 128), (190, 208)], "あ"), "｜目《め》を付け")

    def test_strokes_that_run_off_the_edge_are_not_print(self) -> None:
        page = Image.new("L", (30, 40), 230)
        draw = ImageDraw.Draw(page)
        draw.rectangle((8, 0, 25, 3), fill=0)
        draw.rectangle((10, 15, 20, 22), fill=120)
        left = np.asarray(without_edges(page))[:, :, 0]
        self.assertEqual((left[1, 15], left[18, 15]), (230, 120))

    def test_a_small_tsu_before_its_okurigana_stays(self) -> None:
        self.assertEqual(ruby.attach("決して", ["けっ"], lambda: "決して"), "｜決《けっ》して")
        self.assertEqual(ruby.attach("瞬殺する", ["しゅんさっ"], lambda: "瞬殺する"), "｜瞬殺《しゅんさつ》する")

    def test_a_small_yo_cannot_start_a_kanji(self) -> None:
        self.assertEqual(ruby.small_tsu("｜部費予算《ぶひょさん》を", lambda: ["ぶひ よさん"]), "｜部費予算《ぶひよさん》を")
        self.assertEqual(ruby.small_tsu("｜部費予算《ぶひょさん》を", lambda: ["ぶひょさん"]), "｜部費予算《ぶひょさん》を")
        never = mock.Mock(side_effect=AssertionError)
        for text in ("｜実力《じつりょく》", "｜女優《じょゆう》", "｜今日《きょう》"):
            self.assertEqual(ruby.small_tsu(text, never), text)

    def test_a_long_name_as_most_looks_list_it(self) -> None:
        name = "｜役宮者也《やくみやーものいや》よね"
        right = ["となり", "やくみやーものや"]
        self.assertEqual(ruby.name_by_majority(name, [["となり"], right, right, right]), "｜役宮者也《やくみやーものや》よね")
        self.assertEqual(ruby.name_by_majority(name, [right, right]), name)
        self.assertEqual(ruby.name_by_majority(name, [["やくみやーものいや"], right, right, right]), name)

    def test_a_counter_keeps_the_mark_the_word_has(self) -> None:
        self.assertEqual(ruby.counted_marks("ネズミ一｜匹《びき》｜残《のこ》す"), "ネズミ一｜匹《ぴき》｜残《のこ》す")
        for text in ("三｜匹《びき》", "二｜匹《ひき》", "三｜本《ほん》", "五｜分《ふん》"):
            self.assertEqual(ruby.counted_marks(text), text)

    def test_a_unit_after_a_figure_takes_no_reading(self) -> None:
        self.assertEqual(ruby.attach("2000g!", ["ズーボーシュズル"], lambda: "2000g!"), "2000g!")
        self.assertEqual(ruby.attach("約5m〜10m", ["やく メートル メートル"], lambda: "約5m〜10m"), "｜約《やく》5｜m《メートル》〜10｜m《メートル》")

    def test_the_last_kanji_below_a_line_of_latin(self) -> None:
        self.assertEqual(end_put_back("江垣", "江垣沼", [lambda: "江垣沼", lambda: "汪垣沼"]), "江垣沼")
        self.assertEqual(end_put_back("江垣", "江垣沼", [lambda: "江垣沼", lambda: "江垣"]), "江垣")
        self.assertEqual(end_put_back("江垣", "江垣よ", [lambda: "江垣よ"]), "江垣")

    def test_letter_and_its_voicing_mark_given_apart_are_one(self) -> None:
        from mofu.core.hayai_onnx import joined_marks
        self.assertEqual(joined_marks("ケカ\u3099の", [0.9, 0.8, 0.7, 0.6]), ("ケガの", [0.9, 0.7, 0.6]))
        self.assertEqual(joined_marks("グマ\u3099", [0.9, 0.8]), ("グマ\u3099", [0.9, 0.8]))

    def test_level_line_two_readers_see_alike(self) -> None:
        from mofu.core.reading_checks import line_agreed
        for mine, line, second, right in (
                ("第一課話「優しき心変わらぬ心」......127", "第肆話「優しき心 変わらぬ 心」………127", "第肆話「優しき心 変わらぬ心」127", "第肆話「優しき心 変わらぬ心」......127"),
                ("家具整頓風魔法ブラナバ", "家具整頓風魔法ブラナハ", "家具整頓風魔法ブラナハ", "家具整頓風魔法ブラナハ"),
                ("ジョジョの奇妙妙な冒険委員会委員会", "ジョジョの奇妙な冒険委員会", "ジョジョの奇妙な冒険委員会", "ジョジョの奇妙な冒険委員会"),
                ("第1話「NERV」......47", "第弐話「NERV」…47", "第式話「NERV」…47", "第弐話「NERV」......47"),
                ("第1話「NERV」......47", "第弐話「NERV」…47", "第1話「NERV」…47", "第1話「NERV」......47"),     # two say 1
                ("もっと本気の服はない", "もっと本気の服はな", "もっと本気の服はな", "もっと本気の服はない"),     # cut off at the end
                ("復讐<自己愛", "復讐く自己愛", "復讐く自己愛", "復讐<自己愛"),
                ("あの人キモオタなのよ", "あのスキモオタなのよ", "あの人キモオタなのよ", "あの人キモオタなのよ")):
            with self.subTest(mine=mine, line=line):
                self.assertEqual(line_agreed(mine, line, lambda second=second: second), right)

    def test_drawn_frame_a_few_pixels_off_reads_the_same(self) -> None:
        ocr = LocalOcr()
        ocr._reader = object()
        said = {(240, 120): ("大洗澡", [0.9, 0.34, 0.6]), (220, 100): ("大渋滞", [0.97, 0.42, 0.9]), (260, 140): ("大渋滞", [0.98, 0.4, 0.98])}
        ocr._read_scored = lambda picture: said[picture.size]
        page, region = Image.new("RGB", (600, 600)), (100, 100, 340, 220)
        self.assertEqual(ocr._steady_read(page, region, "大洗澡"), "大渋滞")
        said[(260, 140)] = ("大波滞", [0.98, 0.4, 0.98])
        self.assertEqual(ocr._steady_read(page, region, "大洗澡"), "大洗澡")
        said[(260, 140)] = said[(220, 100)] = ("大洗滞", [0.98, 0.4, 0.98])
        self.assertEqual(ocr._steady_read(page, region, "大渋滞"), "大渋滞")    # put right by the other reader: kept

    def test_line_among_effects_is_read_with_the_effects_covered(self) -> None:
        ocr = LocalOcr()
        page = Image.new("RGB", (600, 400), (200, 200, 200))
        box, beats = (0, 0, 500, 300), [(10, 50, 60, 150), (400, 50, 450, 150)]
        line = (200, 40, 300, 240)
        for b in beats:
            page.paste((0, 0, 0), b)
        ocr._read_text = lambda crop: "ドキ" if crop.getpixel((20, 60)) == (0, 0, 0) or crop.width == 50 else "ふたりきり...!!"
        ocr._line_boxes = lambda _image: [(*b, 0.9) for b in (*beats, line)]
        text, there, shown = ocr._line_among_effects(page, box, "ドキ", beats)
        self.assertEqual((text, there), ("ふたりきり...!!", line))
        self.assertEqual(shown.getpixel((20, 60)), (255, 255, 255))
        self.assertIsNone(ocr._line_among_effects(page, box, "ドキ", beats[:1]))     # one effect: an effect read twice
        self.assertIsNone(ocr._line_among_effects(page, box, "そうか", beats))       # the line itself was read

    def test_very_long_column_is_also_read_in_parts(self) -> None:
        ocr = LocalOcr()
        page, box = Image.new("RGB", (900, 1400), "white"), (700, 500, 800, 1340)
        ocr._split_tall_strip = lambda *_a, **_k: [(700, 500, 800, 1100), (700, 1100, 800, 1340)]
        parts = {600: "心に刺さった台詞と一言一句", 240: "同じだった"}
        ocr._read_text = lambda crop: parts[crop.height]
        gray = np.asarray(page.convert("L"))
        self.assertEqual(ocr._read_in_parts(page, gray, box, "心に刺さった台詞と一言向同じだった"), "心に刺さった台詞と一言一句同じだった")
        parts[600] = "心に刺"                                       # the parts lost something: the whole stays
        self.assertEqual(ocr._read_in_parts(page, gray, box, "心に刺さった台詞と一言向同じだった"), "心に刺さった台詞と一言向同じだった")
        ocr._split_tall_strip = lambda *_a, **_k: [(760, 500, 800, 1100), (700, 500, 750, 1100)]   # two columns
        self.assertEqual(ocr._read_in_parts(page, gray, box, "そのまま"), "そのまま")

    def test_column_of_furigana_is_no_column_of_its_own(self) -> None:
        ocr = LocalOcr()
        ocr._read_text = lambda crop: "あ" if crop.width == 51 else "あの日俺の心に刺さった台詞と一言一句同じだった"
        page = Image.new("RGB", (960, 1378), "white")
        main, small = (721, 537, 779, 1343), (781, 559, 832, 1189)
        self.assertEqual(ocr._real_columns(page, [main, small]), [main])
        ocr._read_text = lambda _crop: "あの日俺の心に刺さった"
        self.assertEqual(ocr._real_columns(page, [main, small]), [main, small])

    def test_heading_with_wide_gaps_is_one_line(self) -> None:
        ocr = LocalOcr()
        ocr._read_text = lambda _crop: "特別読切!!!"
        page = Image.new("RGB", (700, 300))
        row = [(t, (x, 10, x + 60, 70), False) for t, x in (("!!!", 560), ("切", 430), ("読", 290), ("別", 160), ("特", 20))]
        speech = ("最悪だ", (490, 120, 600, 280), False)
        self.assertEqual(ocr._join_spread(page, [row[0], speech, *row[1:]]),
                         [("特別読切!!!", (20, 10, 620, 70), False), speech])
        ocr._read_text = lambda _crop: "特別"                      # does not give all of them: left as they are
        self.assertEqual(ocr._join_spread(page, [*row, speech]), [*row, speech])
        chapter = [("22", (264, 93, 324, 134), False), ("話", (370, 95, 409, 134), False), ("第", (180, 94, 218, 134), False)]
        ocr._read_text = lambda _crop: "第22話"                     # a number in a badge is one piece
        self.assertEqual(ocr._join_spread(page, chapter), [("第22話", (180, 93, 409, 134), False)])
        number = ("128", (20, 200, 80, 240), False)                # a number on its own is no row
        ocr._read_text = lambda crop: "128" if crop.width == 60 else "第22話"
        self.assertEqual(ocr._join_spread(page, [number, *chapter]), [number, ("第22話", (180, 93, 409, 134), False)])
        ocr._read_text = lambda _crop: "あはん"                     # one-letter bubbles in three panels
        far = [(t, (x, 10, x + 60, 70), False) for t, x in (("ん", 640), ("は", 330), ("あ", 20))]
        self.assertEqual(ocr._join_spread(page, far), far)

    def test_moji_boxes_of_an_earlier_page_are_forgotten(self) -> None:
        ocr = LocalOcr()
        ocr._moji_boxes = [(1.0, 2.0, 3.0, 4.0, 0.9)]
        ocr._yolo = ocr._other = lambda *_a: []
        ocr._candidates(Image.new("RGB", (300, 300), "white"), 0.1, ocr.settings)
        self.assertIsNone(ocr._moji_boxes)

    def test_light_rescued_box_uses_tight_pad_instead_of_contact_padded(self) -> None:
        arr = np.full((400, 600, 3), 255, dtype=np.uint8)
        arr[120:140, 120:180] = 0                                   # small inner ink smaller than rescued_box
        arr[120:180, 320:360] = 0
        page = Image.fromarray(arr)
        ocr = LocalOcr()
        ocr.sfx = False
        ocr.furigana = False
        ocr.settings = DetectSettings(tighten=True, pad_cap=0.35)
        rescued_box = (100, 100, 200, 160)
        normal_box = (300, 100, 380, 200)

        def fake_detect(_img: Image.Image) -> tuple[list[tuple], list[tuple], list[tuple]]:
            ocr._tight_boxes = [rescued_box]
            return ([(*rescued_box, 0.56, 0), (*normal_box, 0.90, 0)], [rescued_box, normal_box], [])

        seen_sizes: list[tuple[int, int]] = []

        def fake_speech(crop: Image.Image, _gray: np.ndarray, _box: tuple, **_kw) -> str:
            seen_sizes.append(crop.size)
            return "あ"

        ocr._detect = fake_detect
        ocr._read_speech = fake_speech
        ocr._read_scored = lambda _crop: ("あ", [0.9])
        ocr._read_blocks(page)
        self.assertEqual(ocr._tight_boxes, [])
        # rescued_box skips tighten_to_ink and uses exact +8 margin -> (116, 76); normal_box is tightened + padded
        self.assertIn((116, 76), seen_sizes)
        other = next(sz for sz in seen_sizes if sz != (116, 76))
        self.assertNotEqual(other, (116, 76))
        self.assertGreater(other[1], 76)


class TestPanelsReadingOrder(unittest.TestCase):
    def test_slanted_bordered_gutter_with_crossing_artwork_splits_panels(self) -> None:
        page = np.full((900, 600), 255, dtype=np.uint8)
        for x in range(40, 560):
            y_top_end = int(round(410 - 0.03 * (x - 300)))          # ~1.7° tilted panel borders
            y_bot_start = y_top_end + 36
            page[y_top_end - 3:y_top_end + 1, x] = 20
            page[y_bot_start:y_bot_start + 4, x] = 20
        y_left = int(round(410 - 0.03 * (40 - 300)))
        y_right = int(round(410 - 0.03 * (559 - 300)))
        page[40:y_left + 1, 40:44] = 20                             # separate closed left/right borders per panel
        page[40:y_right + 1, 556:560] = 20
        page[y_left + 36:860, 40:44] = 20
        page[y_right + 36:860, 556:560] = 20
        page[40:44, 40:560] = 20
        page[856:860, 40:560] = 20
        page[120:320, 120:420] = 160                                # top & bottom panel interior tone
        page[540:760, 120:420] = 160
        page[390:470, 270:320] = 30                                 # character/balloon crossing ~8% of gutter width
        panels = layout.panels_in_reading_order(page)
        self.assertEqual(len(panels), 2)
        self.assertLess(panels[0][3], 450)
        self.assertGreater(panels[1][1], 400)

    def test_margin_strip_crossing_horizontal_gutter_still_splits_panels(self) -> None:
        page = np.full((900, 600), 255, dtype=np.uint8)
        page[40:414, 30:34] = 20
        page[40:414, 564:568] = 20
        page[40:44, 30:568] = 20
        page[410:414, 30:568] = 20                                  # top panel bottom border
        page[450:860, 30:34] = 20
        page[450:860, 564:568] = 20
        page[450:454, 30:568] = 20                                  # bottom panel top border
        page[856:860, 30:568] = 20
        page[120:380, 120:460] = 160
        page[500:780, 120:460] = 160
        for y in range(60, 840, 16):                                # magazine lettering crossing gutter (<55% col dark)
            x0 = 574 + ((y // 16) % 2) * 8
            page[y:y + 13, x0:x0 + 8] = 20
        panels = layout.panels_in_reading_order(page)
        self.assertEqual(len(panels), 2)
        self.assertLess(panels[0][3], 450)
        self.assertGreater(panels[1][1], 410)

    def test_white_interior_without_both_frame_borders_is_not_split(self) -> None:
        page = np.full((900, 600), 255, dtype=np.uint8)
        page[20:880, 20:24] = 20
        page[20:880, 576:580] = 20
        page[20:24, 20:580] = 20
        page[876:880, 20:580] = 20
        page[410:413, 60:500] = 20                                  # single interior horizon line (no paired gutter)
        self.assertEqual(layout.panels_in_reading_order(page), [(0, 0, 600, 900)])

    def test_interior_door_frame_capped_by_panel_borders_is_not_split(self) -> None:
        page = np.full((900, 600), 255, dtype=np.uint8)
        page[120:125, 40:560] = 20                                  # enclosing top & bottom borders of 1 panel
        page[775:780, 40:560] = 20
        page[120:780, 40:44] = 20
        page[120:780, 556:560] = 20
        page[120:780, 420:423] = 20                                 # parallel door/wall lines inside the panel
        page[120:780, 445:448] = 20
        page[200:700, 120:320] = 160
        page[200:700, 470:530] = 160
        self.assertEqual(layout.panels_in_reading_order(page), [(0, 0, 600, 900)])

    def test_bold_vertical_lettering_near_margin_is_not_split(self) -> None:
        page = np.full((900, 600), 255, dtype=np.uint8)
        page[60:840, 80:84] = 20                                    # outer left panel border with blank left margin
        page[60:64, 80:560] = 20
        page[836:840, 80:560] = 20
        page[60:840, 556:560] = 20
        for y in range(150, 750, 65):                               # broken vertical lettering blocks near left edge
            page[y:y + 38, 110:150] = 20
        page[200:700, 260:480] = 160
        self.assertEqual(layout.panels_in_reading_order(page), [(0, 0, 600, 900)])

    def test_text_under_a_short_panel_belongs_to_it_unless_panels_beside_come_later(self) -> None:
        text, above = (296, 1189, 535, 1725), (300, 542, 579, 1133)
        beside = (566, 137, 1031, 1509)
        self.assertEqual(layout.panel_index([beside, (141, 0, 609, 720), above], text), 2)    # beside is already read
        self.assertNotEqual(layout.panel_index([(141, 0, 609, 720), above, beside], text), 1)

    def test_panel_index_prefers_max_overlap_and_nested_inset(self) -> None:
        panels = [(900, 0, 1000, 500), (0, 0, 900, 500), (900, 500, 1000, 1000)]
        self.assertEqual(layout.panel_index(panels, (920, 60, 980, 1020)), 2)     # 45.8% in panel 0, 52.1% in panel 2
        self.assertEqual(layout.panel_index(panels, (920, 440, 980, 940)), 2)     # only 12% in panel 0, 88% in panel 2
        nested = [(0, 0, 1000, 1000), (100, 100, 400, 400)]
        self.assertEqual(layout.panel_index(nested, (120, 120, 380, 380)), 1)


class TestRegionVlmCheck(unittest.TestCase):
    def test_region_choice_upgrades_partial_or_uncertain_stylized_text_without_hurting_dialogue(self) -> None:
        self.assertEqual(region_choice("蒼里", [0.27, 0.99, 0.92], "蒼星ミシ"), "蒼星ミシ")
        self.assertEqual(region_choice("蒼星", [0.95, 0.96], "蒼星ミラ"), "蒼星ミラ")
        self.assertEqual(region_choice("これは普通のセリフです", [0.97] * 10, "これは普通のセリフだ"), "これは普通のセリフです")
        self.assertEqual(region_choice("これは普通のセリフです", [0.40] + [0.99] * 9, "これは普通のセリフだ"), "これは普通のセリフです")
        self.assertEqual(region_choice("蒼里", [0.27, 0.99], "蒼" * 20), "蒼里")
        self.assertEqual(region_choice("蒼里", [0.27, 0.99], ""), "蒼里")
        self.assertEqual(region_choice("", [], "蒼星ミラ"), "蒼星ミラ")
        self.assertEqual(region_choice("ン", [0.4], ""), "")

    def test_read_speech_region_check_uses_hybrid_gpu_cpu_policy(self) -> None:
        page = Image.new("RGB", (120, 80), "white")
        gray = np.asarray(page.convert("L"), dtype=np.uint8)
        vlm_calls = 0

        def make_ocr(device: str, text: str, probs: list[float], vlm: str) -> LocalOcr:
            nonlocal vlm_calls
            vlm_calls = 0
            ocr = LocalOcr()
            ocr.furigana = True
            ocr._furi.device = device
            ocr._read_text = lambda img: text
            ocr._read_scored = lambda img: (text, probs)

            def fake_vlm(img: Image.Image) -> str:
                nonlocal vlm_calls
                vlm_calls += 1
                return vlm

            ocr._vlm_text = fake_vlm
            return ocr

        # GPU: even confident truncated hayai triggers VLM check and expands prefix
        gpu_ocr = make_ocr("RTX 3070", "蒼星", [0.95, 0.96], "蒼星ミラ")
        self.assertEqual(gpu_ocr._read_speech(page, gray, (0, 0, 120, 80), region_check=True), "蒼星ミラ")
        self.assertEqual(vlm_calls, 1)

        # CPU + confident hayai: skips VLM
        cpu_conf = make_ocr("CPU", "蒼星", [0.95, 0.96], "蒼星ミラ")
        self.assertEqual(cpu_conf._read_speech(page, gray, (0, 0, 120, 80), region_check=True), "蒼星")
        self.assertEqual(vlm_calls, 0)

        # CPU + low min_prob hayai: calls VLM fallback
        cpu_low = make_ocr("CPU", "蒼里", [0.27, 0.99, 0.92], "蒼星ミシ")
        self.assertEqual(cpu_low._read_speech(page, gray, (0, 0, 120, 80), region_check=True), "蒼星ミシ")
        self.assertEqual(vlm_calls, 1)

        # Normal page scan (region_check=False): never calls VLM on non-looping hayai
        page_ocr = make_ocr("RTX 3070", "蒼星", [0.27, 0.99], "蒼星ミラ")
        self.assertEqual(page_ocr._read_speech(page, gray, (0, 0, 120, 80)), "蒼星")
        self.assertEqual(vlm_calls, 0)

        # Empty hayai on CPU: still calls VLM and rescues text
        cpu_empty = make_ocr("CPU", "", [], "蒼星ミラ")
        self.assertEqual(cpu_empty._read_speech(page, gray, (0, 0, 120, 80), region_check=True), "蒼星ミラ")
        self.assertEqual(vlm_calls, 1)

        # Pure dots on GPU: skips VLM and preserves dots for dot_line check
        gpu_dots = make_ocr("RTX 3070", "...", [0.99], "あいう")
        self.assertEqual(gpu_dots._read_speech(page, gray, (0, 0, 120, 80), region_check=True), "...")
        self.assertEqual(vlm_calls, 0)

        # Lone stray mark disagreed by empty VLM: dropped immediately without a duplicate VLM call later
        gpu_stray = make_ocr("RTX 3070", "ン", [0.40], "")
        self.assertEqual(gpu_stray._read_speech(page, gray, (0, 0, 120, 80), region_check=True), "")
        self.assertEqual(vlm_calls, 1)


class TestV020Upgrades(unittest.TestCase):
    def test_hayai_seg_4class_decode_drops_mask_coeffs(self) -> None:
        from mofu.core.detectors import decode_detections

        out = np.zeros((1, 40, 2), dtype=np.float32)
        out[0, :4, 0] = [320, 320, 100, 200]
        out[0, 4, 0] = 0.85                                         # class 0: text
        out[0, :4, 1] = [100, 100, 60, 40]
        out[0, 5, 1] = 0.60                                         # class 1: sfx
        boxes = decode_detections(out, 1.0, (0, 0), (640, 640), 0.25)
        self.assertEqual([(round(b[4], 2), b[5]) for b in boxes], [(0.85, 0), (0.60, 1)])

    def test_trim_ogkalu_box_preserves_tall_column_below_small_title(self) -> None:
        title = (1009.0, 113.0, 1035.0, 224.0, 0.71, 0)
        column = (990.0, 102.0, 1067.0, 1425.0, 0.92, 0)
        trimmed = LocalOcr._trim_ogkalu_box(column, [title])
        self.assertIsNotNone(trimmed)
        self.assertGreaterEqual(trimmed[1], 224.0)
        self.assertGreater(trimmed[3] - trimmed[1], 1100.0)

    def test_a_box_of_bare_paper_is_blank_and_one_with_faint_letters_is_not(self) -> None:
        from mofu.core.detectors import is_blank

        page = np.full((100, 100), 250, dtype=np.uint8)
        page[10:20, 10:20] = 238                                    # the noise of a JPEG
        page[60:80, 60:64] = 180                                    # a faint stroke
        self.assertTrue(is_blank(Image.fromarray(page), (0.0, 0.0, 50.0, 50.0, 0.7, 0)))
        self.assertFalse(is_blank(Image.fromarray(page), (50.0, 50.0, 100.0, 100.0, 0.7, 0)))

    def test_a_line_cut_in_two_by_the_detectors_is_one_again(self) -> None:
        page = Image.new("RGB", (200, 1000), (255, 255, 255))
        for y in range(20, 900, 30):
            page.paste((0, 0, 0), (100, y, 126, y + 26))
        whole = (90.0, 10.0, 136.0, 910.0, 0.9, 0)
        start = (99.0, 18.0, 128.0, 436.0, 0.44, 0)
        self.assertEqual(LocalOcr._cut_line(page, whole, [start]), start)
        page.paste((255, 255, 255), (90, 436, 136, 520))            # a clear gap: a title and what stands under it
        self.assertIsNone(LocalOcr._cut_line(page, whole, [start]))

    def test_dots_of_a_contents_page_lead_to_its_number_and_an_ellipsis_to_nothing(self) -> None:
        from mofu.core.detectors import leader_end

        def page(dots: int) -> np.ndarray:
            gray = np.full((60, 600), 255, dtype=np.uint8)
            gray[15:45, 20:200:2] = 0                               # the title
            for k in range(dots):
                gray[29:32, 212 + 10 * k:215 + 10 * k] = 0
            left = 212 + 10 * dots + 8
            gray[18:42, left:left + 12] = gray[18:42, left + 16:left + 28] = 0
            return gray

        there = leader_end(page(20), (20, 12, 202, 46))
        self.assertIsNotNone(there)
        self.assertEqual((there[0], there[2]), (420, 448))
        self.assertIsNone(leader_end(page(5), (20, 12, 202, 46)))

    def test_pieces_of_one_note_are_joined_and_repeated_effects_are_not(self) -> None:
        from concurrent.futures import ThreadPoolExecutor

        ocr = LocalOcr()
        ocr._close_crop = lambda image, box: image.crop(box)
        ocr._vlm_text = lambda _im: ""
        ocr._read_text = lambda _im: "ゴメンちょっと..."
        page, seen = Image.new("RGB", (200, 200), (255, 255, 255)), [(8, 8, 62, 92, 0.72, "free")]
        with ThreadPoolExecutor(1) as pool:
            found = [("ゴメン", (40, 10, 60, 60), True), ("ちょっと...", (10, 30, 30, 90), True)]
            ocr._join_pieces(page, seen, pool, found)
            self.assertEqual(found, [("ゴメンちょっと...", (10, 10, 60, 90), True)])
            found = twice = [("ニヤ", (40, 10, 60, 60), True), ("ニヤ", (10, 30, 30, 90), True)]
            ocr._join_pieces(page, seen, pool, found)
            self.assertEqual(found, twice)

    def test_a_line_over_the_top_of_a_balloon_is_cut_off_what_is_in_it(self) -> None:
        from concurrent.futures import ThreadPoolExecutor

        ocr = LocalOcr()
        ocr._read_text = ocr._vlm_text = lambda _im: "!?"
        page, line = Image.new("RGB", (400, 300), (255, 255, 255)), (40, 10, 240, 70)
        with ThreadPoolExecutor(1) as pool:
            found = [("はっ!?", (110, 20, 170, 130), True), ("ドン", (110, 20, 170, 130), True), ("はっ!?", (300, 20, 360, 130), True)]
            ocr._cut_under(page, line, pool, found)
        self.assertEqual(found, [("!?", (110, 70, 170, 130), True), ("ドン", (110, 20, 170, 130), True),
                                 ("はっ!?", (300, 20, 360, 130), True)])

        ImageDraw.Draw(page).rectangle((130, 55, 140, 110), fill=0)            # the ! starts above the cut
        ImageDraw.Draw(page).line((112, 20, 112, 129), fill=0, width=2)        # an outline from the top is no letter
        with ThreadPoolExecutor(1) as pool:
            found = [("はっ!?", (110, 20, 170, 130), True)]
            ocr._cut_under(page, line, pool, found)
        self.assertEqual(found, [("!?", (110, 54, 170, 130), True)])

    def test_two_passages_far_apart_in_one_box_are_parted(self) -> None:
        from mofu.core.detectors import split_wide_gap

        def page(lefts: tuple) -> np.ndarray:
            gray = np.full((200, 300), 255, dtype=np.uint8)
            for x in lefts:
                for y in range(20, 140, 24):
                    gray[y:y + 18, x:x + 18] = 0
            return gray

        apart = page((20, 47, 74, 120, 147))                                    # gaps of 9, one of 28
        self.assertEqual(split_wide_gap(apart, (15, 15, 170, 145)), [(120, 20, 165, 134), (20, 20, 92, 134)])
        for lefts in ((20, 47, 74, 101, 128), (20, 40, 60, 106, 126), (20, 66, 93, 120)):   # even; a level line; one column
            self.assertEqual(split_wide_gap(page(lefts), (15, 15, 150, 145)), [(15, 15, 150, 145)])

    def test_a_drawing_read_as_one_letter_is_left_out(self) -> None:
        engine, page = LocalOcr(), Image.new("L", (100, 100), 255)
        engine._row_quads = {}
        with ThreadPoolExecutor(1) as pool:
            for text, seen, drawing in (("ハ", "", True), ("え", "え", False), ("はい", "", False)):
                engine._vlm_text = lambda crop, seen=seen: seen
                self.assertEqual(engine._drawing_as_letter(page, [text, (20, 20, 40, 40), False], pool), drawing)

    def test_letters_and_digits_as_the_second_reader_sees_them(self) -> None:
        for mine, theirs, kept in (("喜べDIO!!", "喜べD-01!!", "喜べD-01!!"), ("DI-01出ろ", "D-01出ろ", "D-01出ろ"),
                                   ("第弐話「NERV」", "第式話「NER1」", "第弐話「NERV」"), ("CMだ", "CNだ", "CMだ")):
            self.assertEqual(same_but_code(mine, theirs), kept)

    def test_letter_lost_inside_a_slanted_line_is_put_back(self) -> None:
        for mine, theirs, look, kept in (("なったっちゃん", "なったっちゃもん", "なったっちゃもん", "なったっちゃもん"),
                                         ("なったっちゃん", "なったっちゃもん", "なったっ", "なったっちゃん"),
                                         ("前川正之初回デート日12時-15時-15時", "前川正之初回デート日6月30日(土)12時-15時",
                                          "川正之初回デート日6月30日(土)12時-15時", "前川正之初回デート日6月30日(土)12時-15時"),
                                         ("口同右です", "平成口同右です", "平成口同右です", "口同右です")):
            self.assertEqual(letter_put_back(mine, theirs, [lambda look=look: look]), kept)

    def test_effect_as_the_other_reader_sees_it_at_two_sizes(self) -> None:
        for text, seen, reads, kept in (("ガタン", ("ガタガタン", "ガタガタン"), ("ガタガタン", "ガタン", "ガタン"), "ガタガタン"),
                                        ("ガタン", ("ガタガタン", "ガタガタン"), ("ガタン",) * 3, "ガタガタン"),
                                        ("ニャ", ("ニヤ", "ニヤ"), ("ニャ",) * 3, "ニャ"),
                                        ("ハっ!", ("ハァー", "ハァー"), ("ハ", "ハ", "ハァー"), "ハっ!"),
                                        ("ギイ\u3099!", ("ギイ・",) * 2, ("ギイ・", "ギイ\u3099!", "ギイ・"), "ギイ・"),
                                        ("ガタン", ("ガタガタン", "ガタッ"), ("ガタガタン",) * 3, "ガタン"),
                                        ("早乙女ェ", ("早で女ェ",) * 2, ("早で女ェ",) * 3, "早乙女ェ")):
            ocr, vlm, own = LocalOcr(), iter(seen), iter(reads)
            ocr._unsure_effect = lambda _, text, *a: text              # has a test of its own
            ocr._seen_by_vlm = lambda *_, vlm=vlm: next(vlm)
            ocr._read_scored = lambda _, own=own: (next(own), [0.5])
            self.assertEqual(ocr._effect_closer(Image.new("RGB", (90, 90)), text, (20, 20, 60, 60), True, None), kept)

    def test_effect_lost_a_letter_or_took_an_edge(self) -> None:
        for text, seen, reads, kept in (("ヒン", ["ヒャン", "ヒャンッ"], ["ヒャン"] * 3, "ヒャン"),
                                        ("ヒン", ["ヒャン", "ヒャンッ"], ["ヒャン", "ヒン", "ヒャン"], "ヒン"),
                                        ("ニケホ", ["ケホ", "ケホ"], ["ニケホ"] * 3, "ケホ"),
                                        ("ドドド", ["ドド", "ドド"], ["ドドド"] * 3, "ドドド")):
            ocr, vlm, own = LocalOcr(), iter(seen), iter(reads)
            ocr._unsure_effect = lambda _, text, *a: text              # has a test of its own
            ocr._seen_by_vlm = lambda *_, vlm=vlm: next(vlm)
            ocr._read_scored = lambda _, own=own: (next(own), [0.9])
            with self.subTest(text=text, reads=reads):
                self.assertEqual(ocr._effect_closer(Image.new("RGB", (90, 90)), text, (20, 20, 60, 60), True, None), kept)

    def test_faint_letter_and_word_beside_speech(self) -> None:
        ocr, page, box = LocalOcr(), Image.new("RGB", (200, 200)), (20, 20, 60, 60)
        for said, looks, line, kept in ((["ぱ", "ぱ"], ["ぱ"] * 3, "ぽ", "ぱ"), (["る...", "る..."], ["ふ", "ふ...", "る..."], "る…", "る..."),
                                        (["る...", "る..."], ["ふ", "ふ", "ふ"], "る…", ""), (["メ", "オ"], ["メ"] * 3, "メ", ""),
                                        (["ッ", "ッ"], ["ッ"] * 3, "ッ", ""), (["~", "~"], ["〜"] * 3, "〜", "")):
            vlm, own = iter(said), iter(looks)
            ocr._seen_by_vlm = lambda *_, vlm=vlm: next(vlm)
            ocr._read_scored = lambda _, own=own: (next(own), [0.5])
            ocr._line_helper = lambda line=line: mock.Mock(read=lambda _: line)
            with self.subTest(said=said, looks=looks):
                self.assertEqual(ocr._one_letter(page, box, None), kept)
        ocr._seen_by_vlm = lambda *_: "ドタ"
        ocr._read_scored = lambda _: ("ドタ", [0.8])
        ocr._line_helper = lambda: mock.Mock(read=lambda _: "ドタ")
        self.assertTrue(ocr._word_beside_speech(page, box, None, [["すみませんでしたァ", (30, 0, 90, 90), False]]))
        self.assertFalse(ocr._word_beside_speech(page, box, None, [["廊下をドタバタ", (30, 0, 90, 90), False]]))

    def test_effects_read_one_by_one(self) -> None:
        ocr, page = LocalOcr(), Image.new("RGB", (300, 300))
        ocr._seen_by_vlm = lambda *_: "はぁ…"
        ocr._seen_first = [(24, 118, 63, 132, 0.65, -1), (77, 123, 110, 139, 0.53, -1)]
        entry = ["はあ...はぁ", (24, 118, 110, 139), False]
        self.assertEqual([(t, s) for t, _, s in ocr._part_breaths(page, [entry], None)], [("はぁ...", True)] * 2)
        ocr._seen_first = [(24, 118, 63, 132, 0.65, -1), (66, 118, 110, 139, 0.53, -1)]           # まっ|たく close together
        self.assertEqual(ocr._part_breaths(page, [entry], None), [entry])
        ocr._seen_by_vlm = lambda *_: "イラ"
        ocr._read_scored = lambda _: ("イラ", [0.9])
        whole, second, own = (38, 43, 161, 185), (116, 150, 162, 187), (38, 43, 149, 136, 0.5)
        self.assertEqual(ocr._without_nested(page, whole, "イラィラ", [whole, second], [own], None), ("イラ", own[:4]))
        self.assertEqual(ocr._without_nested(page, whole, "ドカン", [whole, second], [own], None), ("ドカン", whole))

    def test_tilted_line_takes_its_place_among_the_rows(self) -> None:
        ocr = LocalOcr()
        ocr._row_quads = {(0, 153, 91, 198): [(2, 199), (0, 175), (86, 153), (92, 178)][1:] + [(2, 199)],
                          (15, 123, 64, 161): [(10, 133), (58, 123), (64, 151), (15, 161)],
                          (0, 151, 217, 223): [(0, 200), (211, 152), (217, 175), (3, 223)],
                          (0, 164, 347, 267): [(0, 245), (342, 164), (347, 187), (3, 268)]}
        found = [("正之", (15, 123, 64, 161), False), ("月30日", (0, 151, 217, 223), False), ("新宿", (0, 164, 347, 267), False)]
        self.assertEqual(ocr._above_row((0, 153, 91, 198), found), 1)
        self.assertIsNone(ocr._above_row((5, 5, 9, 9), found))

    def test_effect_the_reader_is_never_sure_of(self) -> None:
        ocr, page, box = LocalOcr(), Image.new("RGB", (300, 300), "white"), (50, 50, 170, 280)
        pool = mock.Mock(submit=lambda work, *a: mock.Mock(result=lambda: work(*a)))
        for text, looks, prob, seen, blurred, kept in (
                ("あううう", ["あううう", "あううう", "ぬぅっ"], 0.3, ["ぬぅううう"] * 2, "", "ぬぅううう"),
                ("あううう", ["あううう", "あううう", "ぬぅっ"], 0.6, ["ぬぅううう"] * 2, "", "あううう"),
                ("ハっ", ["ハ", "ハ", "ハァー"], 0.4, ["ハァー"] * 2, "", "ハっ"),
                ("ドドド", ["ド"] * 3, 0.3, ["ギッ", ""], "ギュ", "ギュ"),
                ("ふい", ["フ", "TIM", "ッ"], 0.2, ["", "ふい"], "ぶい", "ふい")):
            reads, sights = iter(looks), iter(seen)
            ocr._read_scored = lambda _, reads=reads, prob=prob: (next(reads), [prob])
            ocr._seen_by_vlm = lambda *_, sights=sights: next(sights)
            ocr._vlm_text = lambda _, blurred=blurred: blurred
            with self.subTest(text=text, prob=prob):
                self.assertEqual(ocr._unsure_effect(page, text, box, pool), kept)

    def test_same_sound_twice_in_two_columns(self) -> None:
        ocr = LocalOcr()
        ocr._read_scored = lambda _: ("ハア", [0.9])
        ocr._seen_by_vlm = lambda *_: "ハァ"
        ocr._near = lambda image, *_: image
        for lower, kept in ((30, ["ハァ", "ハァ"]), (0, ["ハアハア"])):          # level columns may be one word
            page = Image.new("RGB", (200, 200), "white")
            for x, y in ((21, 21), (55, 21 + lower)):
                page.paste("black", (x, y, x + 28, y + 56))
            box = (20, 20, 84, 78 + lower)
            with self.subTest(lower=lower):
                self.assertEqual([e[0] for e in ocr._part_breaths(page, [("ハアハア", box, True)], None)], kept)

    def test_row_of_one_sound_runs_behind_a_head(self) -> None:
        ocr, page = LocalOcr(), Image.new("RGB", (900, 200))
        entry, longer = ("ゴゴゴ", (110, 8, 340, 78), True), (111, 6, 414, 80)
        ocr._moji_seen = [(*longer, 0.46, "sfx")]
        for said, line, kept in (("ゴゴゴゴ", "ゴゴゴゴ", ("ゴゴゴゴ", longer, True)), ("ゴゴゴゴ", "ゴゴゴ", entry), ("ゴゴゴド", "ゴゴゴド", entry)):
            ocr._seen_by_vlm = lambda *_, said=said: said
            ocr._line_helper = lambda line=line: mock.Mock(read=lambda _: line)
            with self.subTest(said=said, line=line):
                self.assertEqual(ocr._longer_row(page, entry, [entry], None), kept)
        ocr._seen_by_vlm, ocr._line_helper = (lambda *_: "ゴゴゴゴ"), (lambda: mock.Mock(read=lambda _: "ゴゴゴゴ"))
        self.assertEqual(ocr._longer_row(page, entry, [entry, ("えぇと", (345, 0, 420, 90), False)], None), entry)

    def test_flat_line_by_two_looks_of_three(self) -> None:
        ocr, page, box = LocalOcr(), Image.new("RGB", (300, 100)), (10, 10, 200, 50)
        ocr._reader = object()
        first, right = "ライプよかった皿様推し♡", "ライブよかった凪様推し♡"
        for looks, said, kept in (([right, "ライ\u3099ブよかった凪様推し♡"], "ライブよかった回様推し♡", right),
                                  ([right, right], "ライプよかった回様推し♡", first), ([right, first], "ライブよかった凪様推し♡", first)):
            own = iter(looks)
            ocr._seen_by_vlm = lambda *_, said=said: said
            ocr._read_scored = lambda _, own=own: (next(own), [0.5])
            with self.subTest(looks=looks, said=said):
                self.assertEqual(ocr._flat_closer(page, first, box, False, None), kept)

    def test_an_effect_boxed_in_pieces_is_put_back_whole(self) -> None:
        ocr, page = LocalOcr(), Image.new("RGB", (900, 300))
        ocr._row_quads, ocr.furigana = {}, True
        ocr._moji_seen, ocr._seen_first = [], [(618, 108, 722, 159, 0.4, 1)]
        pieces = [("だ", (696, 129, 722, 157), True), ("だ", (664, 115, 690, 147), True)]
        for own, line, said, kept in (("だだだ", "だだだ", "だだだ", [("だだだ", (618, 108, 722, 159), True)]), ("だだだ", "だだ", "だだだ", pieces),
                                      ("だだ", "だだ", "だだ", pieces)):
            ocr._read_scored = lambda _, own=own: (own, [0.6])
            ocr._seen_by_vlm = lambda *_, said=said: said
            ocr._line_helper = lambda line=line: mock.Mock(read=lambda _: line)
            with self.subTest(own=own, line=line, said=said):
                self.assertEqual(ocr._whole_effects(page, pieces, None), kept)
        ocr._read_scored, ocr._seen_by_vlm = (lambda _: ("だだだ", [0.6])), (lambda *_: "だだだ")
        ocr._line_helper = lambda: mock.Mock(read=lambda _: "だだだ")
        spoken = [("だ", pieces[0][1], False), pieces[1]]
        self.assertEqual(ocr._whole_effects(page, spoken, None), spoken)                      # speech is no piece of an effect

    def test_a_letter_and_the_rest_of_its_word_across_a_face(self) -> None:
        ocr, page = LocalOcr(), Image.new("RGB", (900, 900))
        ocr._row_quads, ocr.furigana = {}, True
        letter, rest = ("グ", (141, 418, 297, 599), True), ("ブッ", (535, 480, 722, 609), True)
        ocr._seen_by_vlm, ocr._read_scored = (lambda *_: "ゲ"), (lambda _: ("ド", [0.4]))
        for sure, line, kept in ((0.9, "ゲブッ", [("ゲブッ", (141, 418, 722, 609), True)]), (0.9, "グフッ", [("ゲ", *letter[1:]), rest]),
                                 (0.6, "ゲブッ", [letter, rest])):
            ocr._moji_seen, ocr._seen_first = [(*letter[1], sure, "sfx"), (*rest[1], sure, "sfx")], []
            ocr._line_helper = lambda line=line: mock.Mock(read=lambda _: line)
            with self.subTest(sure=sure, line=line):
                self.assertEqual(ocr._letter_and_rest(page, [letter, rest], None), kept)

    def test_an_effect_that_starts_with_a_small_tsu_finds_its_first_letter(self) -> None:
        ocr, page, end = LocalOcr(), Image.new("RGB", (1500, 1700)), ("ッス!", (853, 1108, 1441, 1650), True)
        ocr._row_quads, ocr.furigana = {}, True
        ocr._moji_seen = [(0, 753, 446, 1566, 0.47, "sfx")]
        both = (0, 753, 1441, 1650)
        for looks, kept in ((["ゴッ", "ゴッ!", "ゴッ"], ("ゴッ!", both, True)), (["ゴッ", "グゴー", "ゴッ"], end)):
            own = iter(looks)
            ocr._seen_by_vlm = lambda *_, own=own: next(own)
            with self.subTest(looks=looks):
                self.assertEqual(ocr._far_letter(page, end, [end], None), kept)
        ocr._seen_by_vlm = lambda *_: "ゴッ"
        self.assertEqual(ocr._far_letter(page, end, [end, ("ド", (0, 753, 440, 1560), True)], None), end)       # it is an effect of its own

    def test_a_leaning_laugh_is_counted_set_straight(self) -> None:
        ocr, page, laugh = LocalOcr(), Image.new("RGB", (400, 400)), ("アハハ", (220, 127, 292, 309), True)
        ocr._row_quads, ocr.furigana = {}, True
        ocr._moji_seen = [(216, 119, 286, 252, 0.69, "sfx")]
        full = ("アハハハ...", (216, 119, 286, 252), True)
        for looks, kept in ((["アム", "アハハハ…", "アハハハ…", "アハハハ…", "アハハ"], full), (["アハハ", "アム", "ア", "アハハハ…", "アハハハ…"] * 2, laugh),
                            (["イヒヒ"] * 10, laugh)):
            own = iter(looks)
            ocr._line_helper = lambda own=own: mock.Mock(read=lambda _: next(own))
            with self.subTest(looks=looks):
                self.assertEqual(ocr._leaning_laugh(page, laugh), kept)
        ocr._line_helper = lambda: mock.Mock(read=lambda _: "ドキドキ…")
        self.assertEqual(ocr._leaning_laugh(page, ("ドキ", laugh[1], True)), ("ドキ", laugh[1], True))

    def test_strokes_no_other_reader_sees_are_no_effect(self) -> None:
        ocr, page, box = LocalOcr(), Image.new("RGB", (300, 300)), (100, 100, 160, 160)
        ocr._row_quads, ocr.furigana = {}, True
        for text, vlm, line, moji, gone in (("ハハ", "ワン", "Dン", 0.5, True), ("ハハ", "ハハ", "Dン", 0.5, False), ("へっ", "ひひひ", "っうっ", 0, True),
                                            ("ブッ", "ズンッ", "", 0.5, False), ("ナナナ", "ナナナ", "十+十", 0.5, True), ("ナナ", "ナナ", "ナナ", 0.5, False)):
            ocr._moji_seen = [(*box, moji, "sfx")] if moji else []
            ocr._read_scored = lambda _: ("ッ", [0.3])
            ocr._seen_by_vlm = lambda *_, vlm=vlm: vlm
            ocr._line_helper = lambda line=line: mock.Mock(read=lambda _: line)
            with self.subTest(text=text):
                self.assertEqual(ocr._nobody_sees(page, (text, box, True), None), gone)

    def test_faint_lettering_the_first_reader_is_sure_of_stays(self) -> None:
        ocr, page, entry = LocalOcr(), Image.new("RGB", (300, 300)), ("ヨロ...", (100, 100, 160, 160), True)
        ocr._row_quads, ocr.furigana, ocr._moji_seen = {}, True, []
        ocr._line_helper = lambda: mock.Mock(read=lambda _: "30…")
        for mine, moji, gone in (("ヨロ...", 0.4, False), ("ッ", 0.4, True), ("ヨロ...", 0, True)):
            ocr._moji_seen = [(*entry[1], moji, "sfx")] if moji else []
            own = iter(["ヨロ...", "30...", "30..."])
            ocr._seen_by_vlm = lambda *_, own=own: next(own)
            ocr._read_scored = lambda _, mine=mine: (mine, [0.9])
            with self.subTest(mine=mine, moji=moji):
                self.assertEqual(ocr._nobody_sees(page, entry, None), gone)

    def test_a_letter_under_a_dotted_screen(self) -> None:
        ocr = LocalOcr()
        for mine, line, text in (("満", "満", "満"), ("立", "満", ""), ("", "", "")):
            ocr._read_scored = lambda _, mine=mine: (mine, [0.9])
            ocr._line_helper = lambda line=line: mock.Mock(read=lambda _: line)
            with self.subTest(mine=mine):
                self.assertEqual(ocr._through_screen(Image.new("RGB", (80, 80))), text)

    def test_the_mark_of_a_long_line_is_read_near(self) -> None:
        ocr, page = LocalOcr(), Image.new("RGB", (1100, 1400))
        ocr._row_quads, ocr.furigana = {}, True
        entry = ("●｜灰宮先輩《はいみやせんぱい》のイラストも満載です", (1000, 28, 1045, 1308), False)
        ocr._line_helper = lambda: mock.Mock(read=lambda _: "")
        for near, mark in (("◆灰宮先", "◆"), ("◆灰白先", "●"), ("の灰宮先", "●")):
            ocr._read_scored = lambda _, near=near: (near, [0.9])
            with self.subTest(near=near):
                self.assertEqual(ocr._sign_before(page, entry), mark + entry[0][1:])

    def test_the_reading_beside_a_latin_letter(self) -> None:
        ocr, page, box = LocalOcr(), Image.new("RGB", (1100, 1400)), (1000, 28, 1045, 1308)
        ocr._row_quads, ocr.furigana = {}, True
        line = "｜先生公式《せんせいこうしき》X(｜旧《きゅう》ツイッター)はこちら!"
        for looks, said in (([["きゅう"], ["こうしきエックス きゅう"], ["しきエックス"]], line.replace("X", "｜X《エックス》")), ([["きゅう"]] * 8, line),
                            ([["しきエンス"], ["しきエックス"], [], []] + [[]] * 4, line)):
            own = iter(looks)
            ocr._furi = mock.Mock(readings=lambda _, own=own: next(own))
            with self.subTest(looks=looks):
                self.assertEqual(ocr._letter_said(page, box, line), said)

    def test_order_of_a_strip_and_of_two_pairs(self) -> None:
        from mofu.core.boxes import page_order, reading_order
        strip = [(313, y, 604, y + 204) for y in (70, 290, 511, 733)]
        first, second, fourth, aside = (540, 90, 600, 185), (520, 300, 600, 405), (560, 750, 590, 820), (240, 385, 310, 520)
        self.assertEqual(page_order([aside, fourth, second, first], strip, [(0, 0, 640, 1000)], 1000, 640)[0],
                         [first, second, fourth, aside])
        shout, reply, start, end = (112, 1112, 293, 1362), (30, 1315, 86, 1495), (282, 1550, 382, 1825), (107, 1638, 229, 1997)
        self.assertEqual(reading_order([end, start, reply, shout], [(0, 880, 450, 2048)]), [shout, reply, start, end])

    def test_shaky_steps_are_no_number(self) -> None:
        from mofu.core.reading_checks import referee
        self.assertEqual(referee("ヨロ...", "ヨロ...", "30...", "30…"), "ヨロ...")

    def test_strokes_round_a_person_are_no_sound(self) -> None:
        engine, page, box = LocalOcr(), Image.new("RGB", (200, 200)), (20, 20, 80, 80)
        engine._row_quads, engine._moji_detector = {}, lambda: None
        said, lines, looks = {}, {}, {}
        engine._line_helper = lambda: mock.Mock(read=lambda _: lines["now"])
        engine._vlm_text = lambda _: said["now"]
        engine._read_scored = lambda _: looks["now"]
        for text, line, second, look, drawing in (
                ("っつっ", "", "", ("", []), True), ("ッ!!", "ッ", "", ("ッ", [0.9]), False),
                ("ルヘ", "う", "", ("ル", [0.8]), True), ("ナナナ", "++十", "+++", ("ナナナ", [0.7]), True),
                ("シ", "ミ", "ニ", ("シ", [0.3]), True), ("シ", "ミ", "ニ", ("シ", [0.9]), False),
                ("ドド", "ド", "ギ", ("ド", [0.4]), False), ("ギッ", "り", "ギッ", ("ギッ", [0.4]), False)):
            with self.subTest(text=text, look=look):
                lines["now"], said["now"], looks["now"] = line, second, look
                self.assertEqual(engine._effect_is_drawing(page, (text, box, True)), drawing)
        lines["now"], looks["now"] = "", ("ド", [0.3])                   # Moji sure of it: one kana to another reader at every size (ゲ)
        engine._moji_seen = [(*box, 0.9, "sfx")]
        for seen, drawing in (["ゲ"] * 3, False), (["ニン", "ニン", "ニ", "", ""], True):
            own = iter(seen)
            engine._vlm_text = lambda _, own=own: next(own)
            with self.subTest(seen=seen):
                self.assertEqual(engine._effect_is_drawing(page, ("グ", box, True)), drawing)
        engine._moji_detector, engine._moji_seen = object, []          # seen by no detector of lettering
        for look, drawing in ("ド", True), ("バー", False):
            looks["now"] = (look, [0.2])
            self.assertEqual(engine._effect_is_drawing(page, ("バリバリ", box, True)), drawing)

    def test_a_heading_of_one_letter_is_no_heading(self) -> None:
        for head, wanted in (("ド", "はい、出来て"), ("...", "はい、出来て"), ("第1話", "第1話\nはい、出来て")):
            engine = LocalOcr()
            with unittest.mock.patch.object(LocalOcr, "_read_checked", lambda _, part, head=head: head if part.height < 100 else "はい、出来て"):
                text = engine._read_speech(Image.new("RGB", (120, 300), "white"), np.full((300, 120), 255, dtype=np.uint8),
                                           (0, 0, 120, 300), heading_split_y=60)
            self.assertEqual(text, wanted)

    def test_the_number_of_a_chapter_over_its_title_is_a_line_apart(self) -> None:
        engine = LocalOcr()
        engine.furigana, engine._row_quads = False, {}
        engine._ppocr_detector = lambda: None
        engine._vlm_text = engine._third_reading = lambda *_: ""
        page = np.full((200, 200), 255, dtype=np.uint8)
        page[20:60:1, 60:140:4] = page[90:130, 30:170:4] = page[140:180, 30:170:4] = 0
        image, box = Image.fromarray(page).convert("RGB"), (20, 15, 180, 185)
        engine._read_text = lambda crop: "第9話" if crop.height < 80 else "第9話こまろ"
        engine._read_speech = lambda *_: "こまろとせいちょかい"
        parts = engine._part_chapters(image, page, [("第9話こまろとせいちょかい", box, False)], None)
        self.assertEqual([p[0] for p in parts], ["第9話", "こまろとせいちょかい"])
        self.assertLessEqual(parts[0][1][3], parts[1][1][1])
        engine._read_text = lambda crop: "第9話こまろ"                      # on one row with the title
        self.assertEqual(len(engine._part_chapters(image, page, [("第9話こまろとせいちょかい", box, False)], None)), 1)

    def test_a_letter_both_readers_see_otherwise_in_its_own_column_is_mended(self) -> None:
        mend = one_letter_mended
        self.assertEqual(mend("どーっ変なコト聞かないで", "もー", "も―"), "もーっ変なコト聞かないで")
        self.assertEqual(mend("どーっ変なコト聞かないで", "もー", "きー"), "どーっ変なコト聞かないで")    # they disagree
        self.assertEqual(mend("授業サボりすぎて", "授業サボリすぎて", "授業サボリすぎて"), "授業サボりすぎて")    # kind alone
        self.assertEqual(mend("どーっとどーっ", "もー", "もー"), "どーっとどーっ")                    # which of the two?
        self.assertEqual(mend("変なコト", "聞かないで", "聞かないで"), "変なコト")

    def test_only_a_letter_the_reader_doubted_is_mended_from_its_column(self) -> None:
        engine = LocalOcr()
        quads = [([[x, 5], [x + 20, 5], [x + 20, 95], [x, 95]], 1.0, 1.0) for x in (10, 50)]
        engine._ppocr_detector = lambda: mock.Mock(detect_quads=lambda _: quads)
        engine._line_helper = lambda: mock.Mock(read=lambda _: "もー")
        engine._read_text = lambda _: "もー"
        crop = Image.new("RGB", (80, 100), "white")
        for doubt, wanted in ((0.1, "もーっ変なコト"), (0.9, "どーっ変なコト")):
            engine._reader = mock.Mock(read_lettered=lambda *_, d=doubt: ("とーっ変なコトっ", [d] + [0.9] * 7))
            self.assertEqual(engine._columns_alone(crop, (6, 6, 74, 94), "どーっ変なコト"), wanted)

    def test_a_quoted_cross_is_not_a_letter(self) -> None:
        engine = LocalOcr()
        page = Image.new("RGB", (200, 200), "white")
        with ThreadPoolExecutor(1) as pool:
            for text, seen, wanted in (('"メ', '"×"', '"×"'), ('X"...発言は', '"×"...発言は', '"×"...発言は'),
                                       ('"メ', "メ", '"メ'), ('"X"だ', '"X"だ', '"X"だ')):
                engine._vlm_text = lambda crop, seen=seen: seen
                self.assertEqual(engine._quoted_mark(page, text, (50, 50, 80, 90), pool), wanted)
            engine._vlm_text = lambda crop: self.fail("asked")
            self.assertEqual(engine._quoted_mark(page, "「はい」", (50, 50, 80, 90), pool), "「はい」")

    def test_the_number_of_the_page_is_no_line(self) -> None:
        from mofu.core.local_ocr import is_folio

        panels, paper = [(50, 50, 700, 900)], np.full((1000, 750), 255, dtype=np.uint8)
        paper[0:910, 40:710] = 0
        for text in ("128", "(205)", "138-"):
            self.assertTrue(is_folio(text, (350, 950, 390, 965), panels, paper))
        self.assertFalse(is_folio("128", (350, 850, 390, 890), panels, paper))         # in a panel
        self.assertFalse(is_folio("128", (710, 500, 750, 520), panels, paper))         # beside them: a table of contents
        self.assertFalse(is_folio("128", (350, 950, 390, 965), [], paper))
        self.assertTrue(is_folio("128", (350, 950, 390, 965), [(0, 0, 750, 1000)], paper))
        paper[940:980, 100:200] = 0
        self.assertFalse(is_folio("128", (350, 950, 390, 965), [(0, 0, 750, 1000)], paper))   # a panel with a drawing
        self.assertFalse(is_folio("第3話", (350, 950, 390, 965), panels, paper))

    def test_two_passages_far_apart_in_one_column_are_parted(self) -> None:
        from mofu.core.detectors import split_spaced_column

        def page(tops: tuple) -> np.ndarray:
            gray = np.full((240, 100), 255, dtype=np.uint8)
            for y in tops:
                gray[y:y + 18, 30:48] = 0
            gray[20:26, 53:58] = 0                                               # furigana
            return gray

        box = (28, 18, 60, 220)
        self.assertEqual(split_spaced_column(page((20, 42, 64, 106, 128, 150)), box), [(30, 20, 58, 82), (30, 106, 48, 168)])
        for tops in ((20, 42, 64, 100, 122, 144), (20, 60, 100, 140, 180), (20, 42, 64, 86, 128)):   # a space; loose letters; one letter
            self.assertEqual(split_spaced_column(page(tops), box), [box])

    def test_is_blush_hatching_detects_parallel_diagonals_and_ignores_ha(self) -> None:
        import cv2

        from mofu.core.detectors import is_blush_hatching

        blush = np.full((120, 140), 255, dtype=np.uint8)
        for x in (30, 55, 80):
            cv2.line(blush, (x + 15, 25), (x, 75), 0, 3)
        self.assertTrue(is_blush_hatching(blush, (15, 15, 115, 90)))

        ha = np.full((120, 140), 255, dtype=np.uint8)
        cv2.line(ha, (45, 30), (25, 80), 0, 4)
        cv2.line(ha, (75, 30), (95, 80), 0, 4)
        self.assertFalse(is_blush_hatching(ha, (15, 15, 115, 90)))

    def test_ruby_horizontal_top_edge_trim(self) -> None:
        from mofu.core import ruby

        gray = np.full((140, 240), 255, dtype=np.uint8)
        for x in (62, 76, 90, 118, 132):
            gray[44:52, x:x + 8] = 0                                # top furigana characters
        for x in (55, 95, 135):
            gray[58:92, x:x + 30] = 0                               # horizontal kanji characters
        trimmed = ruby.box_with_furigana(gray, (40, 10, 200, 100), "｜最終話《ラストルック》", [], flat=True)
        self.assertGreaterEqual(trimmed[1], 38)
        self.assertLessEqual(trimmed[1], 44)

    def test_read_region_with_angle_rotates_and_maps_back(self) -> None:
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "p.png"
            Image.new("RGB", (600, 800), (255, 255, 255)).save(p)
            ocr = LocalOcr()
            ocr._load_now = lambda: "CPU"
            ocr._read_blocks = lambda *_a, **_kw: self.fail("_read_blocks must not run for rotated crops")
            ocr._read_speech = lambda *_a, **_kw: "テスト"
            ocr._look_again = lambda _crop: None
            ocr._candidates = lambda *a, **k: []
            with patch.object(ocr, "_region_text_ok", side_effect=lambda _c, _g, _b, t, **_kw: t):
                res = ocr.read_region(p, (200, 300, 320, 380), angle=30.0)
            self.assertEqual(len(res), 1)
            self.assertEqual(res[0]["text"], "テスト")
            self.assertTrue(res[0]["manual"])

    def test_split_tall_strip_filters_furigana_quads_and_splits_at_blank_rows(self) -> None:
        gray = np.full((1300, 200), 255, dtype=np.uint8)
        for y in range(60, 1220, 28):
            if 580 <= y <= 630:
                continue                                            # clean zero-ink gap around mid-height
            gray[y:y + 18, 120:142] = 0                             # right main column (connected strip chars)
            gray[y:y + 18, 86:108] = 0                              # left main column
        img = Image.fromarray(gray).convert("RGB")
        ocr = LocalOcr()
        ocr._read_text = lambda _crop: "あ" * 30

        class FakePp:
            def detect_quads(self, crop, **_kw):
                # 2 main columns (w=22) + 2 narrow furigana quads (w=11) that must be ignored
                return [
                    ([[120 - 86 + 24, 24], [142 - 86 + 24, 24], [142 - 86 + 24, 1200], [120 - 86 + 24, 1200]], 0.9, 0.0),
                    ([[24, 24], [46, 24], [46, 1200], [24, 1200]], 0.9, 0.0),
                    ([[70, 50], [81, 50], [81, 200], [70, 200]], 0.8, 0.0),
                ]

        ocr._ppocr = FakePp()
        # Height 700 <= 800 without allow_single_chunk: untouched proactively
        self.assertEqual(ocr._split_tall_strip(img, gray, (86, 50, 142, 750)), [(86, 50, 142, 750)])
        # Multi-column ultra-tall box (1200px): splits right-to-left into clean non-overlapping chunks (<= 4)
        pieces = ocr._split_tall_strip(img, gray, (86, 40, 148, 1240))
        self.assertEqual(len(pieces), 4)
        self.assertGreater(pieces[0][0], pieces[2][2])              # col 1 strictly right of col 2

    def test_mixed_polarity_dark_speech_rescues_with_invert_both_furi_on_and_off(self) -> None:
        gray = np.full((100, 120), 40, dtype=np.uint8)              # semi-dark panel (< p95=200 -> skips dark+p95)
        gray[20:80, 20:100] = 170                                   # mid-grey text/badge -> overall >= 0.35, not p95>=200
        crop = Image.fromarray(gray).convert("RGB")
        ocr = LocalOcr()
        ocr.furigana = False
        # Orig read fails / low confidence; inverted read succeeds cleanly
        ocr._read_scored = lambda im: (
            ("ここは色と欲望", [0.95, 0.94, 0.92])
            if np.asarray(im)[0, 0, 0] > 128
            else ("ここ", [0.20, 0.90])
        )
        self.assertEqual(ocr._read_speech(crop, gray, (0, 0, 120, 100)), "ここは色と欲望")
        ocr.furigana = True
        self.assertEqual(ocr._read_speech(crop, gray, (0, 0, 120, 100)), "ここは色と欲望")

    def test_ruby_attach_kanji_as_furigana_requires_evidence_and_rejects_main_text_copy(self) -> None:
        from mofu.core import ruby

        # Accepted when backed by physical spots + confirmed by closer 2x look
        out = ruby.attach(
            "第一秘匿講堂",
            ["事件現場"],
            lambda: "第一秘匿講堂",
            again=lambda: ["事件現場"],
            places=lambda: [(4, 6)],
        )
        self.assertEqual(out, "第一秘匿｜講堂《事件現場》")
        # Rejected when the listed kanji token is copied verbatim from main text
        copied = ruby.attach(
            "事件現場に着いた",
            ["事件現場"],
            lambda: "事件現場に着いた",
            again=lambda: ["事件現場"],
            places=lambda: [(0, 4)],
        )
        self.assertEqual(copied, "事件現場に着いた")
        # Spaced single-kanji tokens (author-spread ruby) join cleanly when backed by spots + closer look
        spread = ruby.attach(
            "第一秘匿講堂!",
            ["事 件 現 場"],
            lambda: "第一秘匿講堂!",
            again=lambda: ["事", "件", "現", "場"],
            places=lambda: [(0, 6)],
        )
        self.assertEqual(spread, "｜第一秘匿講堂《事件現場》!")
        # Mixed kanji + kana tokens must not merge into one kanji gloss across tokens
        mixed = ruby.attach(
            "第一秘匿講堂",
            ["事 こうどう"],
            lambda: "第一秘匿講堂",
            again=lambda: ["事", "こうどう"],
            places=lambda: [(0, 6)],
        )
        self.assertNotIn("《事こうどう》", mixed)
        # Spaced kanji tokens spelling a main-text substring are still rejected
        spread_copied = ruby.attach(
            "事件現場に着いた",
            ["事 件 現 場"],
            lambda: "事件現場に着いた",
            again=lambda: ["事", "件", "現", "場"],
            places=lambda: [(0, 4)],
        )
        self.assertEqual(spread_copied, "事件現場に着いた")

    def test_detected_panels_dedup_sort_and_nested_inset_panel_index(self) -> None:
        from mofu.core import panels

        raw = [
            (10, 10, 990, 990, 0.90, 3),                            # full-page backdrop
            (12, 12, 988, 988, 0.70, 3),                            # near-duplicate -> dropped
            (550, 20, 970, 420, 0.85, 3),                           # top-right inset panel -> kept
        ]
        deduped = panels.dedup_detected_panels(raw, conf_floor=0.45)
        self.assertEqual(len(deduped), 2)
        ordered = panels.sort_detected_panels(deduped, 1000, 1000)
        self.assertEqual(panels.panel_index(ordered, (650, 80, 900, 250)), ordered.index((550, 20, 970, 420)))

    def test_ruby_attach_fixes_1kana_vlm_typo_via_closer_and_preserves_ateji(self) -> None:
        from mofu.core import ruby

        # 1x splits/misreads 入手 as じゅうしゅ; 2x closer splits にゅう しゅ and repairs cleanly
        out = ruby.attach(
            "ドロップアイテムも入手可能",
            ["じゅうしゅ かのう"],
            lambda: "ドロップアイテムも入手可能",
            again=lambda: ["にゅう しゅ かのう"],
            places=lambda: [(9, 11), (11, 13)],
        )
        self.assertEqual(out, "ドロップアイテムも｜入手《にゅうしゅ》｜可能《かのう》")
        # 可愛 1x あわい repaired by 2x closer かわい (via KNOWN_COMPOUNDS + _settled)
        kawaii = ruby.attach(
            "可愛い",
            ["あわい"],
            lambda: "可愛《あわい》い",
            again=lambda: ["かわい"],
            places=lambda: [(0, 2)],
        )
        self.assertEqual(kawaii, "｜可愛《かわい》い")
        # Genuine author ateji confirmed by 2x closer is never overwritten
        ateji = ruby.attach(
            "この宇宙で",
            ["そら"],
            lambda: "この宇宙で",
            again=lambda: ["そら"],
            places=lambda: [(2, 4)],
        )
        self.assertEqual(ateji, "この｜宇宙《そら》で")
        # Partially marked compound 入手可能 (places=[]) still exposes bare 入手 for 2x typo repair
        compound_gap = ruby.attach(
            "ドロップアイテムも入手可能",
            ["じゅうしゅ かのう"],
            lambda: "ドロップアイテムも入手可能",
            again=lambda: ["にゅうしゅ か のう"],
            places=lambda: [],
        )
        self.assertEqual(compound_gap, "ドロップアイテムも｜入手《にゅうしゅ》｜可能《かのう》")
        # Jukujikun in gap recovery (明日 -> あした) is preserved even when spots=[]
        jukujikun = ruby.attach(
            "明日はソロで冒険者デビューよ!!",
            ["あした", "ぼう けん しゃ"],
            lambda: "明日はソロで冒険者デビューよ!!",
            again=lambda: ["あした", "ぼう けん しゃ"],
            places=lambda: [],
        )
        self.assertEqual(jukujikun, "｜明日《あした》はソロで｜冒険者《ぼうけんしゃ》デビューよ!!")

    def test_ruby_settled_does_not_steal_other_word_reading_and_skips_unrelated_closer(self) -> None:
        from mofu.core import ruby

        # One closer copy of かみ already belongs to 神: do not steal it onto 上《かま》.
        kept = ruby._settled(
            "上の神",
            [((0, 1), 0, "かま"), ((2, 3), 1, "かみ")],
            ["かみ"],
            lambda sp, _r: sp == (0, 1),
        )
        self.assertEqual(kept, [((0, 1), 0, "かま"), ((2, 3), 1, "かみ")])
        # Two closer copies mean both words really had かみ printed: repair proceeds.
        fixed = ruby._settled(
            "上の神",
            [((0, 1), 0, "かま"), ((2, 3), 1, "かみ")],
            ["かみ", "かみ"],
            lambda sp, _r: sp == (0, 1),
        )
        self.assertEqual(fixed, [((0, 1), 0, "かみ"), ((2, 3), 1, "かみ")])

        called = False

        def fail_if_called() -> list[str]:
            nonlocal called
            called = True
            return []

        out = ruby.attach(
            "時間の流れ",
            ["ほんとう"],
            lambda: "時間の流れ",
            again=fail_if_called,
            places=lambda: [],
        )
        self.assertEqual(out, "時間の流れ")
        self.assertFalse(called)

    def test_read_region_normalizes_inverted_and_caps_huge_rotated_crop(self) -> None:
        import shutil
        import tempfile
        from pathlib import Path
        from unittest import mock

        from mofu.app import Api
        from mofu.core.library import Library

        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        page = root / "1.png"
        Image.new("RGB", (200, 300), (255, 255, 255)).save(page)
        engine = mock.Mock(furigana=False, sfx=False, devices=lambda: None)
        seen_pixels: list[tuple] = []
        engine.read_region.side_effect = lambda _path, pixels, **_kw: seen_pixels.append(pixels) or []
        api = Api(Library(root / "data"), engine)
        api.open_paths([str(page)])
        api.read_region(0, [0.8, 0.6, 0.2, 0.1])
        api.read_region(0, [-0.5, -0.5, 1.5, 1.5])
        self.assertEqual(seen_pixels, [(40, 30, 160, 180), (0, 0, 200, 300)])

        capped = LocalOcr._rotated_crop(Image.new("RGB", (200, 300)), (-5000, -5000, 5000, 5000), 25.0)
        self.assertEqual(capped.size, (400, 600))

    def test_box_with_furigana_horizontal_expands_clipped_side_edges_within_cap(self) -> None:
        from mofu.core import ruby

        gray = np.full((120, 300), 255, dtype=np.uint8)
        gray[60:86, 62:214] = 0                                      # horizontal main text ink at x=62..214
        gray[46:55, 76:130] = 0                                      # furigana above main text
        # Box slightly clips left edge of ink (x1=65 > 62) and right edge (x2=211 < 214)
        grown = ruby.box_with_furigana(gray, (65, 58, 211, 88), "｜冒険者《ぼうけんしゃ》")
        self.assertLessEqual(grown[0], 62)
        self.assertGreaterEqual(grown[0], 65 - 6)
        self.assertGreaterEqual(grown[2], 214)
        self.assertLessEqual(grown[2], 211 + 6)
        # Never crosses halfway into a close left neighbour (ox2=63 -> midpoint 64)
        bounded = ruby.box_with_furigana(gray, (65, 58, 211, 88), "｜冒険者《ぼうけんしゃ》", neighbours=[(20, 58, 63, 88)])
        self.assertGreaterEqual(bounded[0], 64)

    def test_perspective_crop_and_read_region_quad_maps_back(self) -> None:
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        capped, _ = LocalOcr._perspective_crop(
            Image.new("RGB", (200, 300)),
            [(-4000.0, -4000.0), (4000.0, -4000.0), (4000.0, 4000.0), (-4000.0, 4000.0)],
        )
        self.assertEqual(capped.size, (400, 600))

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "p.png"
            Image.new("RGB", (400, 600), (255, 255, 255)).save(p)
            ocr = LocalOcr()
            ocr._load_now = lambda: "CPU"
            ocr._retake_card = lambda: None
            ocr._read_blocks = lambda *_a, **_kw: self.fail("_read_blocks must not run for 3D quad crops")
            ocr._read_speech = lambda *_a, **_kw: "真理峰探偵学園"
            ocr._look_again = lambda _crop: None
            ocr._candidates = lambda *a, **k: []
            quad = [(100.0, 260.0), (300.0, 160.0), (300.0, 240.0), (100.0, 340.0)]
            with patch.object(ocr, "_region_text_ok", side_effect=lambda _c, _g, _b, t, **_kw: t):
                res = ocr.read_region(p, (100, 160, 300, 340), quad=quad)
            self.assertEqual(len(res), 1)
            self.assertEqual(res[0]["text"], "真理峰探偵学園")
            self.assertEqual(res[0]["box_2d"], [267, 250, 567, 750])
            expected_quad = [[250, 433], [750, 267], [750, 400], [250, 567]]
            for got, exp in zip(res[0]["quad"], expected_quad, strict=True):
                self.assertAlmostEqual(got[0], exp[0], delta=2)
                self.assertAlmostEqual(got[1], exp[1], delta=2)

    def test_api_read_region_quad_and_set_lines_preserves_quad(self) -> None:
        import shutil
        import tempfile
        from pathlib import Path
        from unittest import mock

        from mofu.app import Api
        from mofu.core.library import Library

        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        page = root / "1.png"
        Image.new("RGB", (200, 300), (255, 255, 255)).save(page)
        seen_quads: list = []
        sample_quad = [[100, 400], [900, 200], [900, 500], [100, 700]]
        engine = mock.Mock(furigana=False, sfx=False, devices=lambda: None)
        engine.read_region.side_effect = (
            lambda _path, _pixels, **kw: seen_quads.append(kw.get("quad")) or [
                {"id": 1, "text": "abc", "box_2d": [200, 100, 700, 900], "quad": sample_quad, "manual": True}
            ]
        )
        api = Api(Library(root / "data"), engine)
        api.open_paths([str(page)])
        out = api.read_region(0, [0.1, 0.4, 0.9, 0.2, 0.9, 0.5, 0.1, 0.7])
        self.assertEqual(seen_quads, [[(20.0, 120.0), (180.0, 60.0), (180.0, 150.0), (20.0, 210.0)]])
        self.assertEqual(out["lines"][0]["quad"], sample_quad)
        api.set_lines(0, [{"s": "abc", "box": [200, 100, 700, 900], "quad": sample_quad, "manual": True}])
        self.assertEqual(api._chapter.pages[0][0]["quad"], sample_quad)

    def test_mofu_project_saves_version_and_hand_flag(self) -> None:
        import json
        import shutil
        import tempfile
        from pathlib import Path
        from unittest import mock

        from mofu import __version__
        from mofu.app import Api
        from mofu.core.library import Library

        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        page = root / "1.png"
        Image.new("RGB", (200, 300), (255, 255, 255)).save(page)
        engine = mock.Mock(furigana=False, sfx=False, devices=lambda: None)
        api = Api(Library(root / "data"), engine)
        api.open_paths([str(page)])
        api.set_lines(0, [{"s": "｜兄様《にいさま》", "box": [100, 100, 300, 300], "hand": True, "manual": True}])
        target = root / "chapter.mofu"
        api._chapter.save_project(target)
        saved = json.loads(target.read_text(encoding="utf-8"))
        self.assertEqual(saved["version"], __version__)
        self.assertTrue(saved["pages"][0]["lines"][0]["hand"])

    def test_export_dataset_splits_detector_and_ocr(self) -> None:
        import importlib.util
        import json
        import shutil
        import tempfile
        from pathlib import Path

        spec = importlib.util.spec_from_file_location(
            "export_dataset",
            Path(__file__).resolve().parents[1] / "scripts" / "export_dataset.py",
        )
        assert spec is not None and spec.loader is not None
        exporter = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(exporter)

        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        page = root / "001.png"
        Image.new("RGB", (400, 600), (240, 240, 240)).save(page)
        proj = root / "ch.mofu"
        proj.write_text(json.dumps({
            "mofu": 1,
            "version": "0.2.0",
            "name": "ch",
            "pages": [{
                "file": "001.png",
                "hash": "unused",
                "lines": [
                    {"s": "｜兄様《にいさま》", "box": [100, 100, 300, 300], "sfx": False},
                    {"s": "真理峰探偵学園", "box": [340, 200, 640, 800], "quad": [[200, 440], [800, 340], [800, 480], [200, 580]], "hand": True, "manual": True},
                    {"s": "", "box": [700, 600, 900, 900], "sfx": True, "hand": True, "manual": True},
                ],
            }],
        }, ensure_ascii=False), encoding="utf-8")

        out = root / "out"
        summary = exporter.export_projects([proj], out)
        self.assertEqual(summary["pages"], 1)
        self.assertEqual(summary["detector_boxes"], 3)
        self.assertEqual(summary["detector_quads"], 1)
        self.assertEqual(summary["ocr_crops"], 2)
        self.assertEqual(summary["hand_boxes"], 2)

        bbox_files = list((out / "detector" / "labels_bbox").glob("*.txt"))
        obb_files = list((out / "detector" / "labels_obb").glob("*.txt"))
        self.assertEqual(len(bbox_files), 1)
        self.assertEqual(len(obb_files), 1)
        bbox_lines = bbox_files[0].read_text(encoding="utf-8").strip().splitlines()
        obb_lines = obb_files[0].read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual([ln.split()[0] for ln in bbox_lines], ["0", "0", "1"])
        self.assertEqual([ln.split()[0] for ln in obb_lines], ["0", "0", "1"])
        self.assertEqual(len(obb_lines[1].split()), 9)

        ocr_rows = [json.loads(line) for line in (out / "ocr" / "labels.jsonl").read_text(encoding="utf-8").splitlines() if line]
        self.assertEqual(len(ocr_rows), 2)
        self.assertEqual(ocr_rows[0]["text_plain"], "兄様")
        self.assertEqual(ocr_rows[0]["text_furi"], "｜兄様《にいさま》")
        self.assertTrue(ocr_rows[1]["is_quad"])
        self.assertTrue((out / "ocr" / ocr_rows[0]["image"]).is_file())
        self.assertTrue((out / "ocr" / ocr_rows[1]["image"]).is_file())

    def test_export_dataset_blocks_traversal_and_hashes_non_ascii_slugs(self) -> None:
        import importlib.util
        import json
        import shutil
        import tempfile
        from pathlib import Path

        spec = importlib.util.spec_from_file_location(
            "export_dataset",
            Path(__file__).resolve().parents[1] / "scripts" / "export_dataset.py",
        )
        assert spec is not None and spec.loader is not None
        exporter = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(exporter)

        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        outside = root / "secret.png"
        Image.new("RGB", (100, 100), (200, 200, 200)).save(outside)

        proj_dir = root / "contrib"
        proj_dir.mkdir()
        (proj_dir / "001.png").write_bytes(outside.read_bytes())
        for title in ("シャーロック 1", "ミナミ 1"):
            (proj_dir / f"{title}.mofu").write_text(json.dumps({
                "mofu": 1,
                "version": "0.2.0",
                "name": title,
                "pages": [
                    {"file": "../secret.png", "hash": "missing", "lines": [{"s": "NG", "box": [10, 10, 90, 90]}]},
                    {"file": "001.png", "hash": "unused", "lines": [{"s": "テスト", "box": [10, 10, 90, 90]}]},
                ],
            }, ensure_ascii=False), encoding="utf-8")

        out = root / "out"
        summary = exporter.export_projects([proj_dir], out)
        self.assertEqual(summary["pages"], 2)
        images = sorted(p.stem for p in (out / "detector" / "images").glob("*.png"))
        self.assertEqual(len(images), 2)
        self.assertNotEqual(images[0], images[1])
        self.assertFalse(any("secret" in name for name in images))

    def test_export_text_skips_empty_bbox_only_lines(self) -> None:
        import shutil
        import tempfile
        from pathlib import Path
        from unittest import mock

        from mofu.app import Api
        from mofu.core.library import Library

        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        page = root / "1.png"
        Image.new("RGB", (200, 300), (255, 255, 255)).save(page)
        engine = mock.Mock(furigana=False, sfx=False, devices=lambda: None)
        api = Api(Library(root / "data"), engine)
        api.open_paths([str(page)])
        api.set_lines(0, [
            {"s": "セリフ", "box": [10, 10, 100, 100]},
            {"s": "", "box": [200, 200, 400, 400], "sfx": True, "hand": True, "manual": True},
        ])
        exported = api._chapter.export_text(True, sfx=True, notes=True)
        self.assertEqual(exported, "/1.png\nセリフ\n")


class TestDoubledBracket(unittest.TestCase):
    def test_brackets_come_from_the_other_reader_only_with_the_same_letters(self):
        ocr = LocalOcr.__new__(LocalOcr)
        page, box = Image.new("RGB", (100, 200)), (20, 20, 60, 180)
        for theirs, kept in (("『解らせる』ことに", "『解らせる』ことに"), ("『解させる』ことに", "「「解らせる」ことに")):
            ocr._vlm_text = lambda crop, theirs=theirs: theirs
            self.assertEqual(ocr._one_opening(page, box, "「「解らせる」ことに"), kept)


class TestReadingBesideOneKanji(unittest.TestCase):
    def test_an_odd_reading_moves_to_the_kanji_it_is_printed_beside(self):
        ocr = LocalOcr.__new__(LocalOcr)
        page, gray = Image.new("RGB", (100, 300)), np.full((300, 100), 255, np.uint8)
        strips = ([(20, 0, 60, 280)], [((62, 100, 74, 140), 0)])
        for seen, kept in (("悪", "愛想｜悪《わり》い"), ("い", "｜愛想悪《わり》い")):
            ocr._read_scored = lambda crop, seen=seen: (seen, [1.0])
            with mock.patch.object(ruby, "strips", return_value=strips):
                self.assertEqual(ocr._beside_one(page, gray, (20, 0, 60, 280), "｜愛想悪《わり》い"), kept)


class TestMadeUpSentence(unittest.TestCase):
    def test_chinese_made_up_over_drawn_shapes_is_dropped(self):
        ocr = LocalOcr.__new__(LocalOcr)
        page, box = Image.new("RGB", (100, 200)), (20, 20, 60, 180)
        ocr._vlm_text = lambda crop: "□×○□△×"
        self.assertEqual(ocr._not_made_up(page, box, "几个中国大区和州"), "")
        self.assertEqual(ocr._not_made_up(page, box, "中国の大区"), "中国の大区")


class TestRereadKanji(unittest.TestCase):
    def test_a_kanji_is_taken_only_before_the_same_two_letters(self):
        self.assertEqual(reread_kanji("音、心のダ", "昔、心の中"), {(0, "昔")})
        self.assertEqual(reread_kanji("音、心のダ", "昔は心"), set())
        self.assertEqual(reread_kanji("音、心のダ", "音、心の"), set())


class TestSafetyNet(unittest.TestCase):
    def test_doubtful_latin_lettering_takes_what_two_looks_agree_on(self) -> None:
        self.assertEqual(latin_choice("HOFTERZLUBERBANG!", "student organization!", "student organization!"), "student organization!")
        self.assertEqual(latin_choice("THFE THE TABLE", "URNHEABLE", "TURNTHETABLE"), "TURNTHETABLE")
        self.assertEqual(latin_choice("HERERERSERTER", "罠ガール全9巻", "DCぽガール全9巻"), "罠ガール全9巻")
        self.assertEqual(latin_choice("FINALI FINITIISYI", "FINAL FANTASY", "FINAL FANTASYVIIREVELATION"), "FINAL FANTASY")
        self.assertEqual(latin_choice("ROMAHAHA", "", "Boatsen"), "")
        self.assertEqual(latin_choice("OOFOHOHOH", "Censt", "Colectuists"), "OOFOHOHOH")
        self.assertEqual(latin_choice("Love.", "Love corne?今好きな人がいる?", "Love corne今好きな人がいる?"), "Love.")

    def test_letters_missed_or_doubled_are_put_right_when_both_other_readers_agree(self) -> None:
        def vote(mine: str, other: str, second: str | None = None) -> str:
            return outvoted(mine, other, lambda: other if second is None else second)

        self.assertEqual(vote("ぼくはりすに出会う。", "ぼくはりすかに出会う"), "ぼくはりすかに出会う。")
        self.assertEqual(vote("さんともいいっぱいお話し...", "さんともいっぱいお話し"), "さんともいっぱいお話し...")
        self.assertEqual(vote("Vtuleeriの方ですね。ゲームを", "Vtuberの方ですねゲームを"), "Vtuberの方ですね。ゲームを")
        self.assertEqual(vote("ちゃんとおお祈りしなきゃ", "ちゃんとお祈りしなきゃ", "ちゃんとおお祈りしなきゃ"), "ちゃんとおお祈りしなきゃ")
        for right, theirs in (("漫画で興奮するなんて", "漫画で興奮すなんて"), ("そよが言っちゃった!", "そよが言っちゃた!"), ("そうねぇ\u3099...", "そうねぇ"), ('X"発言は「嘘」', "発言は「嘘」"), ("俺がそうだとすれば", "億が一そうだとすれば")):
            self.assertEqual(vote(right, theirs), right)

    def test_an_effect_no_other_reader_sees_a_letter_of(self) -> None:
        self.assertEqual(unshared_choice("うな", "ふぁ", "ふぁ"), "ふぁ")
        self.assertEqual(unshared_choice("RAPH???", "", ""), "")                 # men running
        self.assertEqual(unshared_choice("バリ", "ハハ", "N"), "バリ")            # バ is ハ with a mark
        self.assertEqual(unshared_choice("ギ", "キー", ""), "ギ")
        self.assertEqual(unshared_choice("き", "キー", "キ"), "き")
        self.assertEqual(unshared_choice("カン", "ハク", "ケ"), "カン")
        self.assertEqual(unshared_choice("!!", "", ""), "!!")

    def test_furigana_that_is_a_verb_stem_is_not_looked_at_again(self) -> None:
        self.assertEqual(ruby.unread_words("｜返《かえ》り｜咲《ざ》く"), [])
        self.assertEqual([r for _, r in ruby.unread_words("｜昂《たかぞ》って｜喋《しゃ》る")], ["たかぞ", "しゃ"])
        self.assertEqual(ruby.read_again("｜昂《たかぞ》って", "｜昂《たかぶ》って"), "｜昂《たかぶ》って")
        self.assertIn("｜昂《たかぶ》って", ruby.attach("また昂ってきた", ["たかぶ"], lambda: "また昂ってきた", None, lambda: []))
        self.assertEqual(ruby.read_again("｜一歩踏《ぼふ》み", "一歩｜踏《ふ》み"), "一歩｜踏《ふ》み")
        self.assertEqual(ruby.read_again("｜一歩踏《ぼふ》み", "一歩踏み"), "｜一歩踏《ぼふ》み")
        self.assertEqual(ruby.read_again("｜心崎《ここさき》", "心｜崎《さき》"), "｜心崎《ここさき》")      # a name
        self.assertEqual(ruby.read_again("30｜分後《ぷんご》", "30分｜後《ご》"), "30｜分後《ぷんご》")

    def test_one_character_is_outvoted_by_the_two_other_readers(self) -> None:
        def vote(mine: str, line: str, second: str) -> str:
            return outvoted(mine, line, lambda: second)

        self.assertEqual(vote("バンをみそ汁に...", "パンをみそ汁に…", "パンをみそ汁に…"), "パンをみそ汁に...")
        self.assertEqual(vote("超人気芸声声優だ", "超人気若手声優だ", "超人気若手声優だ"), "超人気若手声優だ")
        for mine, line, second in (("空き梓がある", "空き枠がある", "空き梓がある"),       # only one sees another
                                   ("たてまつれな", "たてまついな", "たてまつりな"),       # they do not agree
                                   ("空き梓がある", "空き枠があるよ", "空き枠があるよ"),    # not letter for letter
                                   ("プリーツ", "プリーッ", "プリーッ"), ("エモいやつ?", "エモいやっ?", "エモいやっ?"),
                                   ("ねえ眞希君。", "ねぇ眞希君。", "ねぇ眞希君。")):
            self.assertEqual(vote(mine, line, second), mine)
        for mine, theirs in (("ええと...", "えぇと…"), ("おえっ", "おぇっ"), ("くううっ!", "くうぅっ!"), ("おぃっ!!", "おいっ!!"),
                             ("こんにちはー...あ。", "こんにちはー…ぁ。")):
            self.assertEqual(vote(mine, theirs, theirs), theirs.replace("…", "..."))
        self.assertEqual(vote("効果観面だ。", "効果覿面だ。", "効果覧面だ。"), "効果覿面だ。")             # three kanji
        self.assertEqual(vote("たてまつれな", "たてまついな", "たてまつ山な"), "たてまつれな")
        self.assertEqual(vote("意地汚い/II)そのもの", "意地汚いハエ)そのもの", "意地汚いハエ)そのもの"), "意地汚いハエ)そのもの")
        self.assertEqual(outvoted("そうだな", "そうだな", lambda: self.fail("nobody else is asked")), "そうだな")

    def test_small_print_beside_large_is_read_on_its_own(self) -> None:
        page = np.full((400, 300), 255, np.uint8)
        page[20:380, 20:50] = page[60:260, 110:190] = 0                          # credits, and a name in large print
        box = (15, 15, 200, 385)
        cut = ruby.sizes_apart(page, box)
        self.assertTrue(50 < cut < 110)
        self.assertIsNone(ruby.sizes_apart(page[:, ::-1], (100, 15, 285, 385)))       # small on the right: furigana
        engine, crop, inner = LocalOcr.__new__(LocalOcr), Image.new("RGB", (300, 400)), (15, 15, 200, 385)

        def reads(whole, large, again, small):
            engine._read_scored = lambda c: whole if c.width == 300 else large if c.width > 110 else small
            engine._read_text = lambda c: again
            return engine._read_two_sizes(crop, inner, cut - 15)

        small = ("原案・監修", [0.9])
        self.assertEqual(reads(("理史原案監修", [0.2]), ("理央", [0.9]), "", small), "理央原案・監修")
        self.assertEqual(reads(("理史原案監修", [0.2]), ("理央", [0.3]), "【理央】", small), "理央原案・監修")
        self.assertEqual(reads(("理史原案監修", [0.2]), ("理央", [0.3]), "理吏", small), "")
        self.assertEqual(reads(("理史原案監修", [0.9]), ("理央", [0.9]), "", small), "")
        self.assertEqual(reads(("会ったーーいや", [0.5]), ("会ったー", [0.9]), "", ("いや", [0.9])), "")      # one dash, however long

    def test_lettering_read_as_guessed_dots_is_read_line_by_line(self) -> None:
        engine, crop = LocalOcr(), Image.new("RGB", (300, 80), "white")
        for sure, lines, wanted in ((0.1, "いつのまに仲良く", "いつのまに仲良く"), (0.1, "RAPANA", ""), (0.1, "......", ""),
                                    (0.6, "いつのまに仲良く", "...")):
            engine._read_scored = lambda c, sure=sure: ("...", [sure])
            engine._read_checked_fallback = lambda c, read=None, lines=lines: lines
            self.assertEqual(engine._read_sure(crop, (10, 10, 290, 70)), wanted)

    def test_a_long_note_read_as_a_guess_is_read_line_by_line(self) -> None:
        engine, crop = LocalOcr(), Image.new("RGB", (300, 80), "white")
        for sure, lines, wanted in ((0.29, "タートルが海亀だよね", "タートルが海亀だよね"), (0.29, "", "タートルは海賊だよね"),
                                    (0.65, "タートルが海亀だよね", "タートルは海賊だよね")):
            engine._read_scored = lambda c, sure=sure: ("タートルは海賊だよね", [sure])
            engine._read_checked_fallback = lambda c, read=None, lines=lines: lines
            self.assertEqual(engine._read_sure(crop, (10, 10, 290, 70)), wanted)

    def test_a_line_takes_the_reading_most_like_the_others(self) -> None:
        from types import SimpleNamespace
        engine, line = LocalOcr(), Image.new("RGB", (100, 20), "white")
        for mine, vlm, third, wanted in (("で", "でお・うち炊飯器", "で希、うち炊飯番", "でお・うち炊飯器"), ("仲良く......!?", "仲良く...!?", "仲良く…!?", "仲良く......!?"),
                                         ("ないからパンオワー", "ないからパンさりー", "ないからパンオテー", "ないからパンオワー"), ("", "", "", "")):
            engine._read_text, engine._vlm_text = lambda c, t=mine: t, lambda c, t=vlm: t
            engine._line_helper = lambda t=third: SimpleNamespace(read=lambda c: t)
            self.assertEqual(engine._read_line_by_three(line), wanted)

    def test_lines_read_one_by_one_leave_the_furigana_out(self) -> None:
        from types import SimpleNamespace
        engine = LocalOcr()
        rows = {(10, 10, 60, 18): "あんごうぶん", (10, 20, 280, 40): "暗号文の位置", (10, 44, 100, 64): "ところで",
                (285, 30, 298, 40): "注"}
        quads = [([(a, b), (c, b), (c, d), (a, d)], 1.0, 0) for a, b, c, d in rows]
        engine._ppocr_detector = lambda: SimpleNamespace(detect_quads=lambda *a, **k: quads)
        engine._deskew_quad = lambda image, pts: (*pts[0], *pts[2])
        engine._read_text = lambda box: rows[box]
        self.assertEqual(engine._read_checked_fallback(Image.new("RGB", (300, 80), "white")), "暗号文の位置ところで注")
        self.assertEqual(engine._read_checked_fallback(Image.new("RGB", (298, 80), "white"), engine._read_text), "暗号文の位置ところで")

    def test_a_closer_look_another_reader_confirms(self) -> None:
        from mofu.core.reading_checks import seen_closer
        mine, right = "役居さんともいいっぱいお話し...", "役宮さんともいっぱいお話し..."
        self.assertEqual(seen_closer(mine, [right], lambda: right.replace("...", "…")), right)
        self.assertEqual(seen_closer(mine, ["役宮さんもいっぱい", right], lambda: right), right)      # the wider of the two
        self.assertEqual(seen_closer(mine, [right], lambda: "役営さんともいっぱいお話し"), mine)       # not confirmed
        self.assertEqual(seen_closer("立花さん...と行って", ["立花さんっと行って"], lambda: "立花さんと行って"), "立花さんと行って")
        self.assertEqual(seen_closer("そう...だね", ["そうんだね"], lambda: "そう…だね"), "そう...だね")
        self.assertEqual(seen_closer(mine, [mine, right], lambda: self.fail("nobody else is asked")), mine)
        for given, seen in (("試さずにはいられない", "試さずにはいられな"), ("だいじょうぶ?", "だいじょうぶ?既読18"), ("一歩踏み出して", "歩踏み出して"),
                            ("漫画で興奮するなんて", "漫画で興奮すなんて"), ("迫られませんか?", "迫られませんかっ"), ("ーなぁ親", "ーなあ親"), ("俺がそれを言っ", "俺がそれを言ったせっかくオシャレしてる")):
            self.assertEqual(seen_closer(given, [seen], lambda seen=seen: seen), given)

    def test_a_column_two_boxes_share_is_read_once(self) -> None:
        self.assertEqual(parted_columns([(161, 979, 313, 1504), (168, 780, 287, 1418)]), [(161, 780, 313, 1504)])
        self.assertEqual(parted_columns([(742, 765, 853, 945), (724, 827, 775, 937)]), [(775, 765, 853, 945), (724, 827, 775, 937)])
        beside = [(100, 100, 200, 300), (190, 100, 260, 300)]
        self.assertEqual(parted_columns(beside), beside)
        self.assertTrue(same_row((114, 518, 413, 563), "銭の三 全員悪玉53", (114, 519, 727, 564), "銭の三 全員悪玉53 051"))
        self.assertFalse(same_row((630, 271, 791, 305), "・告白されたことがある?yes/no", (256, 261, 779, 346), "・メール ・告白したことがある?yes/no"))

    def test_effects_and_writing_are_filed_as_the_detectors_see_them(self) -> None:
        ocr = LocalOcr()
        ocr._row_quads = {}
        box, sign = (4, 512, 91, 733), (300, 300, 380, 330)
        ocr._moji_seen, ocr._seen_first = [(*box, 0.86, "sfx")], [(*box, 0.41, 0.0), (*box, 0.28, 1.0)]
        found = [["カチカチ", box, False], ("続き柄", sign, True)]
        ocr._place_labels(found, list)
        ocr._file_effects(found)
        self.assertEqual(found, [("続き柄", sign, False), ("カチカチ", box, True)])       # nobody sees an effect there
        for moji in ([(*box, 0.86, "bubble")], [(*box, 0.45, "sfx")], [(*box, 0.86, "sfx"), (*box, 0.9, "free")]):
            ocr._moji_seen, found = moji, [["カチカチ", box, False]]
            ocr._file_effects(found)
            self.assertEqual(found, [["カチカチ", box, False]])

    def test_a_block_in_two_letterings_is_two_passages(self) -> None:
        ocr, page, block = LocalOcr(), Image.new("RGB", (400, 400), "white"), (100, 100, 200, 300)
        right, left = (160, 100, 200, 300, 0.45, 0), (100, 110, 155, 300, 0.4, 0)
        texts = {46: "おお〜っ!!", 61: "気が利くじゃねーか子分!", 100: "おお〜っ!!気が利くじゃねーか子分!"}
        ocr._read_text = lambda crop: texts[crop.width]
        ocr._parts_seen = [right, left, (*block, 0.7, 0)]
        self.assertEqual(ocr._two_letterings(page, block), [right[:4], left[:4]])
        ocr._parts_seen = [right, left[:4] + (0.2, 0), (*block, 0.7, 0)]              # far surer of the block whole
        self.assertEqual(ocr._two_letterings(page, block), [])
        ocr._parts_seen = [right, left]
        texts[46] = "おおきなこえで"                                                    # letters of one size
        self.assertEqual(ocr._two_letterings(page, block), [])
        texts.update({46: "おお〜っ!!", 100: "おお〜っ!!そして気が利くじゃねーか子分!といった"})      # writing in neither
        self.assertEqual(ocr._two_letterings(page, block), [])

    def test_a_passage_already_parted_is_parted_again_on_less(self) -> None:
        ocr, page, block = LocalOcr(), Image.new("RGB", (400, 400), "white"), (100, 100, 200, 300)
        ocr._read_text = lambda crop: {46: "おお〜っ!!", 61: "気が利くじゃねーか子分!"}.get(crop.width, "おお〜っ!!気が利くじゃねーか子分!")
        ocr._parts_seen = [(160, 100, 200, 300, 0.16, 0), (100, 110, 155, 300, 0.23, 0), (*block, 0.7, 0)]
        self.assertEqual(ocr._two_letterings(page, block), [])
        self.assertEqual(len(ocr._two_letterings(page, block, *PART_AGAIN)), 2)

    def test_a_tilted_page_of_notes_is_read_line_by_line(self) -> None:
        from types import SimpleNamespace

        ocr, sheet = LocalOcr(), Image.new("RGB", (400, 200), "white")
        def quads(slope: float) -> list[tuple]:
            return [([(20, y), (320, y + 300 * slope), (320, y + 24 + 300 * slope), (20, y + 24)], 0.9) for y in (90, 125, 160)]
        level = iter(())
        ocr._reader, ocr._ppocr_detector = object(), lambda: SimpleNamespace(detect_quads=lambda picture: next(level))
        whole, line = [0.5], [0.95]
        ocr._read_scored = lambda crop: ("めちゃくちゃ", whole) if crop.size == sheet.size else ("最近彼女に", line)
        level = iter([quads(-0.2), quads(0), quads(0)])
        self.assertEqual([t for t, _ in ocr._tilted_lines(sheet)], ["最近彼女に"] * 3)
        rows = [(f"{side}{y}", (x, y, x + 300, y + 60), False) for x, side in ((0, "a"), (320, "b")) for y in (0, 80, 160, 240)]
        ocr._row_quads = {box: [(box[0], box[1] + 40), (box[2], box[1]), (box[2], box[3] - 40), (box[0], box[3])] for _, box, _ in rows}
        self.assertEqual(ocr._join_rows(sheet, rows), rows)                                    # two sheets side by side
        level = iter([quads(0)])
        self.assertEqual(ocr._tilted_lines(sheet), [])                                         # not tilted
        line[0] = 0.5
        level = iter([quads(-0.2), quads(0), quads(0)])
        self.assertEqual(ocr._tilted_lines(sheet), [])                                         # no surer by the line
        whole[0] = 0.9
        self.assertEqual(ocr._tilted_lines(sheet), [])                                         # reads well as it is

    def test_the_rest_of_a_box_ends_where_its_own_text_does(self) -> None:
        ocr, rest = LocalOcr(), (400, 890, 520, 1390)
        self.assertEqual(ocr._rest_seen(rest), rest)
        ocr._parts_seen = [(432, 923, 516, 1129, 0.1, 0), (433, 922, 517, 1160, 0.09, 0), (432, 923, 470, 1300, 0.3, 0)]
        self.assertEqual(ocr._rest_seen(rest), (432, 922, 517, 1160))

    def test_a_kanji_two_readers_agree_on_in_the_whole_block(self) -> None:
        name, second = "萬田銀咲郎", lambda: "葛田銀次郎"
        self.assertEqual(agreed_kanji(name, second, lambda: "萬田銀次郎"), "萬田銀次郎")
        self.assertEqual(agreed_kanji(name, second, lambda: "萬田銀吹郎"), name)
        self.assertEqual(agreed_kanji(name, second, lambda: "萬田銀次"), name)
        self.assertEqual(agreed_kanji("おっき", lambda: "おつき", lambda: self.fail("no kanji differs")), "おっき")

    def test_a_reading_far_from_two_that_agree_gives_way(self) -> None:
        self.assertEqual(outvoted("コレや!!", "っしゃ!!", lambda: "コしゃ!!"), "っしゃ!!")
        self.assertEqual(outvoted("コレや!!", "っしゃ!!", lambda: "コレゃ!!"), "コレや!!")
        self.assertEqual(outvoted("聞こえないフリ", "聞こえないつり", lambda: "聞こえないつり")[:5], "聞こえない")

    def test_a_made_up_reading_is_the_same_all_over_the_page(self) -> None:
        whole = "これが｜暮明《クラガリ》の"
        self.assertEqual(ruby.as_beside([whole, "｜所詮《しょせん》暮｜明《クワガリ》という"]), [whole, "｜所詮《しょせん》｜暮明《クラガリ》という"])
        for other in ("暮｜明《あけ》という", "｜明《クワガリ》という", "｜暮明《クワガリ》という"):
            self.assertEqual(ruby.as_beside([whole, other]), [whole, other])

    def test_a_small_vowel_is_made_large_only_when_its_own_reader_sees_it_so(self) -> None:
        self.assertEqual(vowels_kept_small("ーなぁ親父", "ーなあ親父", ["ーなぁ親父", "なぁ親父"]), "ーなぁ親父")
        self.assertEqual(vowels_kept_small("めんどくせぇ", "めんどくせえ", ["めんどくせぇ", "めんどくせえ"]), "めんどくせえ")
        self.assertEqual(vowels_kept_small("パンチ", "バンチ", []), "バンチ")
        self.assertEqual(outvoted("はあ...", "はぁ…", lambda: "はぁ…"), "はぁ...")
        self.assertEqual(outvoted("はあ...", "はぁ…", lambda: "はあ…"), "はあ...")

    def test_one_doubted_box_round_two_passages_is_parted(self) -> None:
        beside = (316, 889, 404, 1372)
        self.assertEqual(sorted(drop_nested([(*beside, 0.65), (317, 894, 526, 1395, 0.34)])), [beside, (404, 894, 526, 1395)])
        self.assertEqual(sorted(drop_nested([(941, 153, 978, 228, 0.5), (903, 147, 931, 197, 0.48), (903, 147, 977, 215, 0.3)])),
                         [(903, 147, 941, 215), (941, 153, 978, 228)])
        self.assertEqual(drop_nested([(*beside, 0.65), (317, 894, 526, 1395, 0.6)]), [(317, 894, 526, 1395)])

    def test_a_reader_changes_its_mind_only_with_another(self) -> None:
        def ask(mine: str, looks: list[str], others: list[str], doubted: bool = False) -> str:
            return second_thoughts(mine, [lambda t=t: t for t in looks], lambda: others, doubted)

        self.assertEqual(ask("いるくせにテムメェー", ["いるくせにテんメェー"] * 2 + ["いるくせにデスメェー"], ["んなこイいるくせにテんメェー", "テルメェー"]), "いるくせにテんメェー")
        self.assertEqual(ask("おぉ〜っ!!気が利く", ["おお〜っ!!気が利く"] * 3, ["", "おお~っ!!気が利く"]), "おお〜っ!!気が利く")
        self.assertEqual(ask("なぁ親父", ["なあ親父", "なぁ親父", "なあ親父"], ["", "なあ親父"]), "なぁ親父")       # one look still sees it small
        self.assertEqual(ask("どこだよいい", ["どこだよ"] * 3, ["どこだよ", "どこだよ…"]), "どこだよ...")
        self.assertEqual(ask("金田一一探偵", ["金田一探偵"] * 3, ["金田一探偵"] * 2), "金田一一探偵")
        self.assertEqual(ask("すッすみません", ["すッすみません"] * 3, ["", "すッすみませんでしたァ~ッ!!"], True), "すッすみませんでしたァ〜ッ!!")
        self.assertEqual(ask("すみません", ["すみません", "すみませんでしたァ〜ッ", "すみません"], ["", "すみませんでしたァ~ッ!!"], True), "すみませんでしたァ〜ッ!!")
        self.assertEqual(ask("はやく来い", ["はやく来い"] * 3, ["", "はやく来いよな早く"]), "はやく来い")
        self.assertEqual(ask("すみません", ["すみませんでしたァ〜ッ"] * 3, ["すみません", "すみませんでしたァ~ッ!!"], True), "すみませんでしたァ〜ッ!!")
        # the third reader sees no more than mine either: a drawing below it
        self.assertEqual(ask("筋肉痛", ["筋肉痛"] * 3, ["筋肉痛月にT", "筋肉痛"], True), "筋肉痛")

    def test_a_cry_is_counted_as_two_other_readers_do(self) -> None:
        for mine, right in (("......ははははは", "......はははは"), ("いやいやいやいやいや", "いやいやいやいや"), ("そそそそそんなわけ", "そそそそんなわけ"),
                            ("ジョボボボボボボ", "ジョボボボボボ"), ("ふふふ", "ふふふふ")):
            self.assertEqual(outvoted(mine, right, lambda right=right: right), right)
            self.assertEqual(outvoted(mine, right, lambda mine=mine: mine), mine)
        self.assertEqual(outvoted("するなんて", "すなんて", lambda: "すなんて"), "するなんて")
        self.assertEqual(outvoted("やれエエエエエ!!", "やれェエエエ!!", lambda: "やれェエエエ!!"), "やれエエエエ!!")
        self.assertEqual(outvoted("エエエエエ!!", "エエぐエエ!!", lambda: "ぐエエエ!!"), "ぐエエエエ!!")
        self.assertEqual(outvoted("エエエエエ!!", "エエぐエエ!!", lambda: "エエエエ!!"), "エエエエエ!!")

    def test_letters_two_closer_looks_share_and_brackets_without_a_partner(self) -> None:
        from mofu.core.reading_checks import balanced, seen_closer
        mine, vlm = "美花ちゃん!ご正花さん", "花ちゃん!で立花さん"
        self.assertEqual(seen_closer(mine, [vlm, "ミ花ちゃん!で立花さん"], lambda: vlm), "美花ちゃん!で立花さん")
        self.assertEqual(seen_closer(mine, ["花ちゃん!で立花さん"], lambda: "花ちゃん!こ正花さん"), mine)
        bank, other = "中条長官。ナニワ銀行", "中条長官。ナミワ銀行"
        self.assertEqual(seen_closer(bank, [other], lambda: "中糸長官。ナミワ銀行", lambda: "長官。ナミワ銀行長官。ナニワ銀行ナニワ銀行"), bank)
        self.assertEqual(seen_closer(bank, [other], lambda: "中糸長官。ナミワ銀行", lambda: "長官"), other)
        chapter = ("第1話「最後に解く者", ["第七夢「最後に解く者"], lambda: "第七号「最後に解く者")
        self.assertEqual(seen_closer(*chapter, lambda: "第七号「最後に解く"), "第七話「最後に解く者")
        self.assertEqual(seen_closer(*chapter), "第1話「最後に解く者")
        egg = "3の声タマゴかけてしょうゆたらすのよ"       # a run read as something else altogether is no vote for one letter
        self.assertEqual(seen_closer(egg, ["この声タマゴかけてしようわけですのよ"], lambda: "そのたタマゴかけてしょうわたらすのよ"), egg)
        self.assertEqual(seen_closer("ヤンクチャンピオンCOMICS", ["ヤングチャンピオン"], lambda: "ヤングチャンピオンCOMICS"), "ヤングチャンピオンCOMICS")
        right = "威容から〈日本最後の砦〉とさえ"
        self.assertEqual(outvoted("威容から〈日本最後の砦”とさえ", right, lambda: right), right)
        self.assertEqual(outvoted("威容から〈日本最後の砦”とさえ", right, lambda: "威容から日本最後の砦とさえ"), "威容から〈日本最後の砦”とさえ")
        self.assertEqual([balanced(t) for t in ("「あ『い』」", "狐」", "「(あ」)", "あ")], [True, False, False, True])
        self.assertEqual(ruby.not_said_twice("ヤングコミックス｜COMICS《ヤングコミックス》と｜LED《エルイーディー》"), "ヤングコミックスCOMICSと｜LED《エルイーディー》")

    def test_a_rare_kanji_read_oddly_is_noticed(self) -> None:
        self.assertEqual([r for _, r in ruby.unread_words("｜鬼《おに》の｜囁《さきゃ》き、｜呟《つぶや》き")], ["さきゃ"])
        self.assertEqual(ruby.read_again("｜鬼《おに》の｜囁《さきゃ》き", "鬼の｜囁《ささや》き"), "｜鬼《おに》の｜囁《ささや》き")

    def test_two_boxes_of_one_row_of_a_list_are_joined(self) -> None:
        engine, page = LocalOcr(), Image.new("RGB", (1000, 400), "white")
        engine._read_text = lambda crop: "184着目横並び「狐」 035"
        engine._line_helper = lambda: mock.Mock(read=lambda crop: "184着目横並び「狐」 035")
        rows = [(f"{n}着目横並び", (300, 100 + 60 * k, 480, 140 + 60 * k), False) for k, n in enumerate((184, 185, 186, 187))]
        rest, far = ("兆し", (510, 280, 560, 320), False), ("043", (900, 160, 940, 200), False)
        joined = engine._join_rows(page, [*rows, rest, far])
        self.assertEqual(joined[3], ("187着目横並び兆し", (300, 100 + 180, 560, 320), False))
        self.assertEqual(len(joined), 5)
        self.assertEqual(len(engine._join_rows(page, [*rows[1:], rest])), 4)         # three lines are no list
        # the chapters' numbers and, further off, their titles in a column of their own; a lone line there is something else
        titles = [(f"「題{k}」", (580, 100 + 60 * k, 700, 140 + 60 * k), False) for k in range(4)]
        self.assertEqual([e[0] for e in engine._join_rows(page, [*rows, *titles])], [f"{n}着目横並び「題{k}」" for k, n in enumerate((184, 185, 186, 187))])
        self.assertEqual(len(engine._join_rows(page, [*rows, titles[0]])), 5)
        self.assertEqual(engine._join_rows(page, [*rows, ("狐」 035", (510, 100, 560, 140), False)])[0][0], "184着目横並び「狐」 035")

    def test_new_reading(self) -> None:
        from mofu.core.reading_checks import new_reading

        for seen, text in (("早乙女ェ!!", "早で女ェ!!オマエやれよ!"), ("コミコミで", "フミコミでヨロシクー!!"), ("その上", "その声タマゴ"), ("よしょ", "よいよ")):
            self.assertTrue(new_reading(seen, text), seen)
        for seen, text in (("この話前にも", "あれっ私この話前にもしたっけ?"), ("あざとすぎ", "はわん"), ("ontents", "OOFOHOHOH"), ("ロ", "Bえっ")):
            self.assertFalse(new_reading(seen, text), seen)

    def test_net_word(self) -> None:
        from mofu.core.reading_checks import net_word, same_reading

        self.assertTrue(net_word("脱出ゲーム", 0.99, True))
        self.assertTrue(net_word("カチャ", 0.9, True))
        self.assertFalse(net_word("し", 0.99, True))         # a stroke of the art
        self.assertFalse(net_word("くし", 0.87, True))
        self.assertFalse(net_word("和奈", 0.69, True))
        self.assertTrue(net_word("ド", 0.71, False))
        self.assertFalse(net_word("バ", 0.37, False))
        self.assertFalse(net_word("12", 0.99, False))        # a page number
        self.assertTrue(same_reading("ヨロシク!", "ヨロシク！"))
        self.assertFalse(same_reading("", ""))

    def test_upright_quad(self) -> None:
        from mofu.core.detectors import upright_quad

        self.assertIsNone(upright_quad([[0, 0], [200, 0], [200, 40], [0, 40]]))
        slope = [[0, 0], [160, 120], [136, 152], [-24, 32]]    # 200 x 40, running down to the right
        tl, tr, br, bl = upright_quad(slope)
        self.assertAlmostEqual(tl[0], bl[0])                   # the ends stand upright
        self.assertAlmostEqual(tr[0], br[0])
        self.assertAlmostEqual((tr[1] - tl[1]) / (tr[0] - tl[0]), 0.75, places=3)

    def test_net_keeps_only_new_text_both_readers_agree_on(self) -> None:
        from concurrent.futures import ThreadPoolExecutor
        from types import SimpleNamespace

        ocr = LocalOcr(use_gpu=False)
        ocr._row_quads = {}
        boxes = [(10, 10, 60, 110, 0.9, "bubble"), (200, 10, 260, 110, 0.9, "object"), (400, 10, 460, 110, 0.9, "sfx")]
        ocr._moji_detector = lambda: SimpleNamespace(detect=lambda image, floor: boxes)
        ocr._ppocr_detector = lambda: None
        seen = iter([("渋谷", [0.9, 0.9]), ("ドン", [0.9, 0.9])])
        ocr._read_scored = lambda picture: next(seen)
        opinions = iter(["渋谷", "トン", "トン"])
        ocr._third_reading = lambda image, box: "ドン"
        ocr._vlm_text = lambda picture: next(opinions)
        found: list = [("セリフ", (10, 10, 60, 110), False)]
        with ThreadPoolExecutor(1) as pool:
            ocr._safety_net(Image.new("RGB", (600, 200), "white"), [(10, 10, 60, 110)], [], pool, found)
        self.assertEqual(found[1:], [("渋谷", (200, 10, 260, 110), True)])

    def test_net_looks_for_the_first_letters_of_a_lone_small_tsu(self) -> None:
        from concurrent.futures import ThreadPoolExecutor
        from types import SimpleNamespace
        for lone, at, sure, wanted in (("ッ", (300, 10, 360, 110), 0.9, ["ト"]), ("ドッ", (300, 10, 360, 110), 0.9, []),
                                       ("ッ", (500, 10, 560, 110), 0.9, []), ("ッ", (300, 10, 360, 110), 0.7, [])):
            ocr = LocalOcr(use_gpu=False)
            ocr._row_quads, ocr._seen_first = {}, []
            ocr._moji_detector = lambda at=at: SimpleNamespace(
                detect=lambda image, floor: [(*at, 0.08, "sfx")] if floor <= 0.08 else [])
            ocr._ppocr_detector = lambda: None
            ocr._read_scored = lambda picture, sure=sure: ("ト", [sure])
            ocr._vlm_text = lambda picture: "ト"
            found: list = [(lone, (200, 120, 240, 160), True)]
            with ThreadPoolExecutor(1) as pool:
                ocr._safety_net(Image.new("RGB", (600, 200), "white"), [], [], pool, found)
            self.assertEqual([entry[0] for entry in found[1:]], wanted)

    def test_net_takes_doubtful_effects_read_surely_and_blocks_two_others_agree_on(self) -> None:
        from concurrent.futures import ThreadPoolExecutor
        from types import SimpleNamespace

        def run(moji: list, first: list, mine: tuple, theirs: str, third: str) -> list:
            ocr = LocalOcr(use_gpu=False)
            ocr._row_quads = {}
            ocr._seen_first = first
            ocr._moji_detector = lambda: SimpleNamespace(detect=lambda image, floor: moji)
            ocr._ppocr_detector = lambda: None
            ocr._read_scored = lambda picture: mine
            ocr._vlm_text = lambda picture: theirs
            ocr._third_reading = lambda image, box: third
            found: list = []
            with ThreadPoolExecutor(1) as pool:
                ocr._safety_net(Image.new("RGB", (600, 200), "white"), [], [], pool, found)
            return [entry[0] for entry in found]

        box = (200, 10, 360, 60)
        self.assertEqual(run([], [(*box, 0.2, 1)], ("ばーん", [0.9] * 3), "ばーん", ""), ["ばーん"])
        self.assertEqual(run([], [(*box, 0.2, 1)], ("フフフ", [0.8] * 3), "フフフ", "コ"), [])       # marks of movement
        self.assertEqual(run([], [(*box, 0.05, 1)], ("ばーん", [0.9] * 3), "ばーん", ""), [])
        self.assertEqual(run([(*box, 0.7, "sfx")], [], ("われ", [0.5] * 2), "わわ", "わわ"), ["わわ"])
        self.assertEqual(run([(*box, 0.7, "sfx")], [], ("われ", [0.5] * 2), "わわ", "わね"), [])
        self.assertEqual(run([(*box, 0.3, "sfx")], [], ("ロロ", [0.8] * 2), "ロロロ", "ロロロ"), [])

    def test_speech_and_the_shout_that_ends_it_are_joined(self) -> None:
        from concurrent.futures import ThreadPoolExecutor

        speech, effect, both = (10, 10, 50, 100), (40, 105, 80, 160), (10, 10, 80, 160)

        def run(words: tuple, whole: str, other: str, sure: float) -> list:
            ocr = LocalOcr(use_gpu=False)
            ocr._read_text = lambda picture: whole
            ocr._vlm_text = lambda picture: other
            found: list = [[words[0], speech, False], ["次", (300, 10, 350, 100), False], (words[1], effect, True)]
            with ThreadPoolExecutor(1) as pool:
                ocr._join_split(Image.new("RGB", (400, 200), "white"), [(*both, sure, "x")], pool, found)
            return [tuple(entry) for entry in found]

        apart = [("｜潰《つぶ》すぞ", speech, False), ("次", (300, 10, 350, 100), False), ("コラ", effect, True)]
        self.assertEqual(run(("｜潰《つぶ》すぞ", "コラ"), "潰すぞコラ", "潰すぞコラ", 0.8), [("｜潰《つぶ》すぞコラ", both, False), apart[1]])
        self.assertEqual(run(("ロ...", "キョ"), "キョロ...", "キョロ…", 0.6)[0], ("キョロ...", both, False))
        self.assertEqual(run(("｜潰《つぶ》すぞ", "コラ"), "潰すぞコラ", "渡すぞコラ", 0.8), apart)
        self.assertEqual(run(("｜潰《つぶ》すぞ", "コラ"), "潰すぞコラ", "潰すぞコラ", 0.2), apart)

    def test_a_letter_lent_by_a_label_found_later_is_dropped(self) -> None:
        from concurrent.futures import ThreadPoolExecutor

        speech, label = (10, 10, 110, 110), (90, 100, 130, 115)
        ocr = LocalOcr(use_gpu=False)
        ocr._furigana = lambda image, gray, box, text: text.replace("日本", "｜日本《にっぽん》")

        def run(again: str) -> str:
            ocr._read_speech = lambda crop, gray, box: again
            found: list = [["そのために横｜日本《にっぽん》を", speech, False], ("横須賀基地", label, True)]
            with ThreadPoolExecutor(1) as pool:
                ocr._drop_label_letters(Image.new("RGB", (200, 200), "white"), {0: (speech, speech)}, pool, found)
            return found[0][0]

        self.assertEqual(run("そのために日本を"), "そのために｜日本《にっぽん》を")
        self.assertEqual(run("そのため日本を"), "そのために横｜日本《にっぽん》を")      # a letter of the speech went too
        self.assertEqual(run("そのために目本を"), "そのために横｜日本《にっぽん》を")    # read otherwise

    def test_complete_line_adds_the_letter_cut_off(self) -> None:
        ocr = LocalOcr(use_gpu=False)
        ocr._row_quads = {}
        image, box = Image.new("RGB", (400, 400), "white"), (100, 100, 300, 260)
        quad = [(100, 100), (300, 200), (300, 260), (100, 160)]
        pts = [[100, 100], [300, 200], [300, 260], [100, 160]]
        found = [("探偵学", (110, 100, 270, 250), False)]
        ocr._complete_line(image, pts, quad, box, found, lambda picture, line: (0.9, "探偵学園"))
        self.assertEqual(found, [("探偵学園", (100, 100, 300, 260), False)])
        self.assertEqual(ocr._row_quads, {(100, 100, 300, 260): quad})
        other = [("探偵学", (110, 100, 270, 250), False)]
        ocr._complete_line(image, pts, quad, box, other, lambda picture, line: (0.9, "別の文字列"))
        self.assertEqual(other, [("探偵学", (110, 100, 270, 250), False)])      # never swapped for something else
        ocr._row_quads = {}
        level = [[100, 100], [300, 100], [300, 160], [100, 160]]
        same = [("探偵学", (110, 100, 270, 160), False)]
        ocr._complete_line(image, level, None, (100, 100, 300, 160), same, lambda picture, line: (0.9, "探偵学"))
        self.assertEqual(same, [("探偵学", (110, 100, 270, 160), False)])      # read alike: the box is left alone


class TestV025Fixes(unittest.TestCase):
    def test_the_upper_row_is_read_before_the_lower_one(self) -> None:
        page = [(1, 0, 383, 434)]
        right, left, low_right, low_left = (292, 26, 372, 166), (38, 14, 108, 157), (302, 229, 347, 367), (31, 245, 103, 364)
        self.assertEqual(reading_order([low_left, low_right, left, right], page), [right, left, low_right, low_left])
        near = (302, 180, 347, 367)                                                  # no clear gap: down the right side first
        self.assertEqual(reading_order([low_left, near, left, right], page), [right, near, left, low_left])

    def test_a_bubble_beside_an_earlier_one_comes_with_it(self) -> None:
        page = [(96, 28, 1230, 875)]
        aside, mark, speech = (728, 84, 764, 226), (1049, 507, 1100, 538), (894, 384, 977, 671)
        first = [(1119, 154, 1222, 365), (943, 109, 1024, 337)]
        self.assertEqual(reading_order([aside, speech, mark, *first], page), [*first, mark, speech, aside])

    def test_reading_order_bubble_almost_straight_below(self) -> None:
        # Median short side 60, so one character is about 20 px
        upper, under, clear = (100, 100, 160, 300), (165, 310, 225, 500), (200, 310, 260, 500)
        page = [(0, 0, 1000, 1000)]
        self.assertEqual(reading_order([under, upper], page), [upper, under])     # 5 px to the right: top first
        self.assertEqual(reading_order([clear, upper], page), [clear, upper])     # its own column: right first
        beside = (165, 200, 225, 400)
        self.assertEqual(reading_order([upper, beside], page), [beside, upper])   # side by side: right first

    def test_a_panel_seen_too_short_is_taken_from_the_smaller_page(self) -> None:
        from mofu.core import panels
        from mofu.core.boxes import page_order
        left = [(65, 423, 339, 616), (64, 636, 339, 787), (65, 806, 339, 1015)]
        short, whole, corner = (174, 5, 768, 738), (345, 0, 764, 1090), (63, 0, 384, 407)
        name, perfect, rich, world = (665, 56, 720, 213), (84, 262, 132, 389), (378, 818, 456, 1038), (82, 822, 131, 999)
        texts = [name, perfect, rich, world]
        mended = panels.mend_cut_short([*left, short], [*left, whole, corner], texts)
        self.assertEqual(mended, [*left, whole])
        ordered, _ = page_order(texts, mended, [(0, 0, 768, 1092)], 1092, 768, [*left, short, corner])
        self.assertEqual(ordered, [name, rich, perfect, world])
        # every text already lies in a panel: nothing is touched
        self.assertEqual(panels.mend_cut_short([*left, short], [*left, whole, corner], [name, world]), [*left, short])

    def test_looking_at_the_smaller_page_for_panels_changes_nothing_else(self) -> None:
        from unittest.mock import patch
        ocr = LocalOcr(Path("missing"))
        ocr._detected_panels, ocr._doubtful_panels, ocr._parts_seen = [(1, 1, 9, 9)], [(2, 2, 9, 9)], ["part"]

        def look(image, floor, used):
            self.assertEqual(used.imgsz, 640)
            ocr._detected_panels, ocr._doubtful_panels = [(0, 0, 50, 50)], []
            ocr._parts_seen += ["other"]
            return []

        with patch.object(ocr, "_yolo", look):
            self.assertEqual(ocr._panels_when_small(Image.new("RGB", (60, 60)), ocr.settings), [(0, 0, 50, 50)])
        self.assertEqual((ocr._detected_panels, ocr._doubtful_panels, ocr._parts_seen),
                         ([(1, 1, 9, 9)], [(2, 2, 9, 9)], ["part"]))

    def test_sort_detected_panels_slanted_gutter(self) -> None:
        from mofu.core import panels

        # Three tall panels side by side with slanted gutters: the rectangles overlap and the left one starts highest
        right, middle, left = (831, 257, 1234, 1618), (570, 165, 936, 1442), (0, 35, 617, 1386)
        self.assertEqual(panels.sort_detected_panels([left, right, middle], 1920, 1350), [right, middle, left])

        # A tall panel beside a stack: finish it before the stack on its left
        top, tall = (104, 91, 1030, 668), (376, 689, 804, 1462)
        far, l1, l2 = (807, 682, 1031, 1487), (96, 685, 421, 1110), (99, 1091, 448, 1491)
        self.assertEqual(panels.sort_detected_panels([l1, l2, far, top, tall], 1600, 1114), [top, far, tall, l1, l2])

    def test_reading_order_of_inset_and_overlapping_panels(self) -> None:
        from mofu.core import panels
        from mofu.core.boxes import reading_order

        def order(boxes: list[tuple], detected: list[tuple], height: int, width: int) -> list[int]:
            ordered = panels.sort_detected_panels(detected, height, width)
            return [boxes.index(b) for b in reading_order(boxes, ordered)]

        # An inset in the top right corner is read before the big panel it is drawn in, and there right goes before left
        host, inset = (11, 0, 1179, 1208), (732, 0, 1074, 615)
        greeting, ladies = (993, 134, 1022, 334), (908, 815, 994, 1172)
        gasp, reply = (259, 514, 279, 558), (184, 864, 239, 1031)
        self.assertEqual(order([greeting, ladies, gasp, reply], [host, inset], 1760, 1179), [0, 1, 2, 3])

        # An inset in the bottom left corner is read after what is above it
        self.assertEqual(order([(700, 100, 760, 300), (60, 800, 100, 900)], [(0, 0, 1000, 1000), (20, 700, 400, 980)],
                               1000, 1000), [0, 1])

        # The left half of a panel found again as a panel of its own does not go before the right half
        self.assertEqual(order([(692, 887, 793, 1285), (489, 862, 535, 1021), (128, 859, 175, 988)],
                               [(6, 800, 960, 1363), (78, 796, 550, 1368)], 1378, 960), [0, 1, 2])

    def test_cut_page_uses_detected_panels_where_they_hold_the_text(self) -> None:
        from mofu.core import panels

        cut = [(0, 0, 1000, 400), (0, 400, 1000, 1400)]
        lower = [(520, 420, 980, 880), (20, 420, 480, 880), (20, 900, 980, 1380)]
        texts = [(800, 50, 860, 200), (700, 500, 760, 700), (100, 500, 160, 700), (800, 1000, 860, 1200)]
        self.assertEqual(panels.fill_cut_with_detected(cut, lower, texts, 1400, 1000), [cut[0], *lower])
        self.assertEqual(panels.fill_cut_with_detected(cut, lower[1:2], texts, 1400, 1000), cut)

    def test_page_order(self) -> None:
        from mofu.core.boxes import page_order

        def order(boxes: list[tuple], detected: list[tuple], width: int, height: int, doubtful: list[tuple] = ()) -> list[int]:
            ordered, _ = page_order(boxes, detected, [(0, 0, width, height)], height, width, doubtful)
            return [boxes.index(b) for b in ordered]

        # The name of the book over the left panel is read before the whole row
        row = [(520, 100, 980, 600), (20, 100, 480, 600), (20, 640, 980, 1380)]
        texts = [(20, 60, 200, 85), (800, 150, 860, 350), (300, 150, 360, 350), (700, 700, 760, 900)]
        self.assertEqual(order(texts, row, 1000, 1400), [0, 1, 2, 3])
        # A label far above a panel is part of a drawing nobody saw as a panel, not a title
        self.assertEqual(order([(300, 100, 420, 130), (800, 150, 860, 350)], row[2:] + [(20, 1390, 980, 1400)], 1000, 1400),
                         [1, 0])

        # Under the lowest panels: after the whole row; beside a panel reaching further down, after its own panel only
        texts = [(800, 700, 860, 800), (600, 1385, 900, 1398), (300, 700, 360, 800)]
        self.assertEqual(order(texts, [(520, 640, 980, 1380), (20, 640, 480, 1380)], 1000, 1400), [0, 2, 1])
        self.assertEqual(order(texts, [(520, 640, 980, 1380), (20, 640, 480, 1400)], 1000, 1400), [0, 1, 2])

        # Two four-panel strips: down the right one first, each under its own title
        strips = [(x, y, x + 450, y + 300) for y in (100, 420, 740, 1060) for x in (520, 20)]
        texts = [(600, 60, 800, 90), (900, 150, 940, 250), (900, 1100, 940, 1200), (100, 60, 300, 90), (400, 150, 440, 250)]
        self.assertEqual(order(texts, strips, 1000, 1400), [0, 1, 2, 3, 4])

        # A bubble across the gutter is read with the panel above when it stands beside a bubble of that one
        stacked = [(0, 0, 1000, 400), (0, 420, 1000, 800)]
        self.assertEqual(order([(800, 250, 860, 640), (300, 200, 360, 380), (100, 480, 160, 700)], stacked, 1000, 800), [0, 1, 2])

        # A strip's name of two letters is nearly as tall as it is wide
        self.assertEqual(order([(900, 150, 940, 250), (720, 50, 800, 104)], strips, 1000, 1400), [1, 0])
        # Words below the lowest panel, across the gutter: read last, whichever panel is nearest
        self.assertEqual(order([(450, 1150, 600, 1390), (200, 140, 360, 500)],
                               [(670, 20, 980, 980), (518, 10, 661, 1137), (87, 0, 508, 1182)], 1000, 1400), [1, 0])

        # A caption under the tall right panel, which was seen too short: read with it, not with the nearer left column
        tall = [(520, 20, 980, 900), (20, 20, 480, 440), (20, 460, 480, 900), (20, 920, 480, 1380)]
        texts = [(900, 60, 950, 200), (560, 960, 640, 1150), (300, 60, 360, 200), (300, 960, 360, 1100)]
        self.assertEqual(order(texts, tall, 1000, 1400), [0, 1, 2, 3])

        # The magazine's line down the left margin stands under the wide top panel too, but beside the lower row: read last
        wide = [(0, 0, 980, 500), (520, 520, 920, 980), (80, 520, 500, 980)]
        texts = [(700, 100, 800, 400), (20, 530, 60, 960), (800, 560, 860, 700), (380, 580, 440, 700)]
        self.assertEqual(order(texts, wide, 1000, 1000), [0, 2, 3, 1])

        # Text no sure panel holds: the doubtful panel around it is used, and read in its turn
        lower = [(520, 700, 980, 1380), (20, 700, 480, 1380)]
        texts = [(300, 300, 360, 500), (800, 750, 860, 900), (300, 750, 360, 900)]
        self.assertEqual(order(texts, lower, 1000, 1400, [*lower, (20, 20, 980, 680)]), [0, 1, 2])
        # also where the page was cut, but not finely enough: the message up in its own panel, then the words below it
        sure = [(20, 10, 980, 650), (50, 980, 950, 1250)]
        texts = [(130, 800, 660, 920), (835, 1080, 940, 1230), (465, 710, 570, 740)]
        ordered, _ = page_order(texts, sure, [(0, 0, 1000, 680), (0, 680, 1000, 1400)], 1400, 1000, [*sure, (55, 700, 960, 965)])
        self.assertEqual([texts.index(b) for b in ordered], [2, 0, 1])

    def test_page_order_of_rows_doubled_panels_and_credits(self) -> None:
        from mofu.core.boxes import page_order

        # portraits with their names under them: the upper row is read whole before the lower one
        names = [(325, 446, 614, 531), (67, 446, 253, 531), (486, 799, 671, 885), (277, 802, 462, 927), (62, 788, 255, 875)]
        self.assertEqual(page_order(names[::-1], [], [(0, 0, 844, 1200)], 1200, 844)[0], names)
        # one panel detected twice, each time short of it at one side: captions on the right, phone, caption on the left
        panel = [(3694, 4539, 4035, 5425), (3168, 4709, 3582, 5699), (2092, 4712, 2719, 4837), (1857, 4987, 2487, 5335), (597, 4750, 945, 5877)]
        twice = [(1064, 4401, 4275, 6037), (418, 4400, 3212, 6070)]
        self.assertEqual(page_order(panel[::-1], twice, [(0, 0, 4299, 6071)], 6071, 4299)[0], panel)
        # the credits and the chapter's name in a strip between the title art and the first panel
        art, below = (0, 7, 1050, 427), (0, 479, 1142, 1022)
        strip = [(559, 125, 617, 299), (664, 433, 1114, 482), (22, 435, 346, 478), (910, 592, 1058, 765), (218, 683, 327, 857)]
        self.assertEqual(page_order(strip[::-1], [art, below], [(0, 0, 1179, 1723)], 1723, 1179)[0], strip)

    def test_reading_order_inside_a_panel(self) -> None:
        from mofu.core.boxes import reading_order

        def order(boxes: list[tuple], width: int, height: int) -> list[int]:
            return [boxes.index(b) for b in reading_order(boxes, [(0, 0, width, height)])]

        # Well above and near: read first, although to the left
        self.assertEqual(order([(685, 254, 844, 574), (98, 627, 243, 938), (404, 1150, 580, 1552), (272, 1226, 349, 1448)],
                               1125, 1600), [0, 1, 2, 3])
        # A tall column starting just under the end of a free-standing line, and to its right
        self.assertEqual(order([(918, 722, 1094, 1005), (860, 903, 889, 1091), (734, 731, 853, 856)], 1444, 2048), [0, 1, 2])
        # A lone ん above the answer on the left: the right column is still read to its end first
        self.assertEqual(order([(458, 78, 509, 262), (388, 350, 470, 535), (153, 87, 181, 115), (95, 144, 125, 242)], 547, 781), [0, 1, 2, 3])
        # A flat label beside a column it belongs to is read after that column
        self.assertEqual(order([(1009, 1157, 1234, 1524), (840, 1104, 979, 1141)], 1440, 2048), [0, 1])

    def test_slanted_gutter_between_two_rows(self) -> None:
        from mofu.core import panels

        rows = [(764, 710, 1037, 1182), (183, 711, 780, 1280), (0, 714, 259, 1164),
                (742, 1210, 1037, 1600), (280, 1193, 752, 1600), (0, 1088, 330, 1600)]
        self.assertEqual(panels.sort_detected_panels(rows[::-1], 1600, 1125), rows)

    def test_sort_detected_panels_staggered_and_inset(self) -> None:
        from mofu.core import panels

        # Tall right panel beside two stacked left panels (no global Y-cut; X-cut or DAG puts R -> L1 -> L2)
        r = (520, 40, 960, 760)
        l1 = (40, 40, 490, 380)
        l2 = (40, 410, 490, 760)
        self.assertEqual(panels.sort_detected_panels([l2, l1, r], 1000, 1000), [r, l1, l2])

        # Thin page-number footer strip is ignored by XY-cut
        page = np.full((1000, 700), 255, dtype=np.uint8)
        page[40:920, 40:660] = 180
        page[40:44, 40:660] = 10
        page[916:920, 40:660] = 10
        page[40:920, 40:44] = 10
        page[40:920, 656:660] = 10
        page[955:975, 330:370] = 10                                  # tiny footer page number
        self.assertEqual(panels.panels_in_reading_order(page), [(0, 0, 700, 1000)])

    def test_merge_effects_partial_pair_and_giant_protection(self) -> None:
        from mofu.core.boxes import merge_effects

        # Similar-size SFX overlapping ~35% merges into one box
        merged = merge_effects([(100, 100, 200, 200, 0.8), (165, 100, 265, 200, 0.7)])
        self.assertEqual(merged, [(100, 100, 265, 200)])

        # Giant confident SFX does not swallow a much smaller distinct confident SFX
        # バタ and a stride away バタ: the box running over both is no effect; one over three letters of a word is
        pair = [(500, 251, 642, 387, 0.48), (234, 251, 361, 387, 0.3), (255, 249, 622, 389, 0.3)]
        self.assertEqual(sorted(merge_effects(pair)), [(234, 251, 361, 387), (500, 251, 642, 387)])
        self.assertEqual(len(merge_effects([(0, 0, 340, 100, 0.5), (0, 0, 100, 100, 0.6), (120, 0, 220, 100, 0.6), (240, 0, 340, 100, 0.6)])), 1)
        # こそ, こそ side by side, a step apart: two effects
        self.assertEqual(len(merge_effects([(62, 795, 98, 848, 0.5), (70, 928, 107, 980, 0.5), (62, 795, 98, 848, 0.6),
                                            (70, 928, 107, 980, 0.6), (62, 795, 107, 980, 0.41)])), 2)
        # ピ and タ... far down a slant are one word (ピタ...)
        self.assertIn((68, 776, 376, 900), merge_effects([(92, 785, 134, 830, 0.45), (299, 857, 366, 895, 0.53), (68, 776, 376, 900, 0.41)]))
        kept = merge_effects([(0, 0, 500, 200, 0.85), (420, 20, 490, 100, 0.75)])
        self.assertEqual(len(kept), 2)

    def test_region_choice_mean_prob_065(self) -> None:
        # mean = 0.795 > 0.65 -> keep hayai's "大渋滞" instead of VLM "大派滞"
        self.assertEqual(region_choice("大渋滞", [0.45, 0.96, 0.975], "大派滞"), "大渋滞")
        # mean = 0.55 < 0.65 -> accept VLM
        self.assertEqual(region_choice("大派滞", [0.40, 0.60, 0.65], "大渋滞"), "大渋滞")

    def test_furi_model_ask_downscales_oversized_image(self) -> None:
        import io
        import json
        from pathlib import Path
        from unittest import mock

        from mofu.core.furi_model import FuriganaModel

        fm = FuriganaModel(Path("."))
        fm._address = "http://127.0.0.1:1"
        fm._key = "k"
        captured: dict = {}

        def fake_urlopen(req, timeout=0):
            body = json.loads(req.data.decode("utf-8"))
            url = body["messages"][0]["content"][0]["image_url"]["url"]
            import base64
            raw = base64.b64decode(url.split(",", 1)[1])
            captured["size"] = Image.open(io.BytesIO(raw)).size
            resp = io.BytesIO(json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode())
            cm = mock.MagicMock()
            cm.__enter__.return_value = resp
            return cm

        with mock.patch("mofu.core.furi_model._open", side_effect=fake_urlopen):
            big = Image.new("RGB", (3200, 2400), "white")
            self.assertEqual(fm.ask(big, "OCR2:", 100), "ok")
        w, h = captured["size"]
        self.assertLessEqual(max(w, h), 1600)
        self.assertLessEqual(w * h, 1_205_000)

    def test_a_hanging_connection_is_given_up_soon_but_a_slow_answer_is_awaited(self) -> None:
        import socket
        import threading
        import time
        import urllib.error

        from mofu.core import furi_model

        def answer_late(server: socket.socket) -> None:
            link, _ = server.accept()
            link.recv(4096)
            time.sleep(0.6)
            link.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
            link.close()

        with mock.patch.object(furi_model, "CONNECT_SECONDS", 0.2):
            with socket.create_server(("127.0.0.1", 0)) as server:
                threading.Thread(target=answer_late, args=(server,), daemon=True).start()
                with furi_model._open(f"http://127.0.0.1:{server.getsockname()[1]}/", timeout=10) as answer:
                    self.assertEqual(answer.read(), b"ok")
            waited: list = []

            def hang(address: tuple, timeout: float, *_: object) -> None:
                waited.append(timeout)
                raise TimeoutError("timed out")

            with mock.patch("socket.create_connection", hang), self.assertRaises(urllib.error.URLError):
                furi_model._open("http://127.0.0.1:9/", timeout=10)
            self.assertEqual(waited, [0.2])

    def test_ruby_katakana_base_jukujikun_and_small_tsu_fix(self) -> None:
        from mofu.core import ruby

        # Jukujikun 何処 -> どこ
        self.assertEqual(ruby.attach("何処に行く", ["どこ"], lambda: "何処に行く"), "｜何処《どこ》に行く")
        # Katakana base タイムマシン -> そいつ with spots evidence
        self.assertEqual(
            ruby.attach("タイムマシンが", ["そいつ"], lambda: "タイムマシンが", places=lambda: [(0, 6)]),
            "｜タイムマシン《そいつ》が",
        )
        # Invalid trailing small tsu しゅんさっ -> しゅんさつ when dictionary confirms 瞬殺
        self.assertEqual(ruby.attach("瞬殺だ", ["しゅんさっ"], lambda: "｜瞬殺《しゅんさっ》だ"), "｜瞬殺《しゅんさつ》だ")
        # Real small tsu inside compound is untouched
        self.assertFalse(ruby._bad_small_tsu("はっぱい"))
        self.assertFalse(ruby._bad_small_tsu("がっこう"))
        self.assertTrue(ruby._bad_small_tsu("しゅんさっ"))

    def test_api_reveal_page_respects_copied_flag(self) -> None:
        import shutil
        import tempfile
        from pathlib import Path
        from unittest import mock

        from mofu.app import Api
        from mofu.core.library import Library

        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        page = root / "1.png"
        Image.new("RGB", (100, 100), "white").save(page)
        api = Api(Library(root / "data"), mock.Mock(furigana=False, sfx=False, devices=lambda: None))
        opened = api.open_paths([str(page)])
        self.assertTrue(opened["can_reveal"])
        api._chapter.copied = True
        res = api.reveal_page(0)
        self.assertIn("error", res)

    def test_framed_panels_cuts_thin_dark_brown_borders(self) -> None:
        from mofu.core import panels

        page = np.full((1000, 700), 245, dtype=np.uint8)
        # Cream interior with medium dark-brown outer frame (gray=70)
        page[60:940, 80:620] = 205
        page[60:68, 80:620] = 70
        page[932:940, 80:620] = 70
        page[60:940, 80:88] = 70
        page[60:940, 612:620] = 70
        # Thin horizontal divider and double-line vertical split in the top tier
        page[320:325, 80:620] = 70
        page[60:325, 344:349] = 70
        page[60:325, 357:362] = 70
        got = panels.panels_in_reading_order(page)
        self.assertEqual(len(got), 3)
        # Top-right, top-left, then bottom
        self.assertGreater(got[0][0], got[1][0])
        self.assertLess(got[0][1], got[2][1])
        self.assertLess(got[1][1], got[2][1])

    def test_furigana_expands_tight_right_edge_before_ocr2(self) -> None:
        class StubFuri:
            def text(self, img: Image.Image) -> str:
                return ""

            def __init__(self) -> None:
                self.widths: list[int] = []

            def readings(self, img: Image.Image) -> list[str]:
                self.widths.append(img.width)
                return ["そいつ"]

        ocr = LocalOcr()
        ocr._start_furigana = lambda: None
        ocr._furigana_used = lambda: None
        ocr._read_text = lambda _img: ""
        ocr._furi = StubFuri()
        page = Image.new("RGB", (400, 400), (255, 255, 255))
        gray = np.full((400, 400), 255, dtype=np.uint8)
        # Main vertical column inside box (100..150, 80..320)
        for y in (95, 135, 175, 215, 255):
            gray[y:y + 30, 108:142] = 20
        # Small furigana strip sitting past box x2=150 (at 154..170, within 0.45*char of col x2=142)
        for y in (100, 128, 156):
            gray[y:y + 18, 154:170] = 20
        ocr._furigana(page, gray, (100, 80, 150, 320), "タイムマシン")
        # Expanded crop width must reach noticeably past raw x2 + 2*pad + 8 (76)
        self.assertGreaterEqual(ocr._furi.widths[0], (170 + 20) - (100 - 6))

    def test_ogkalu_covering_small_title_still_trims_instead_of_dropping(self) -> None:
        ocr = LocalOcr()
        page = Image.new("RGB", (600, 1000), (255, 255, 255))
        page.paste((0, 0, 0), (515, 200, 545, 800))                 # the synopsis; bare paper would not be kept
        # YOLO found only the small title at top; ogkalu found title + huge synopsis below
        ocr._yolo = lambda _im, _fl, _u: [(500, 60, 560, 130, 0.90, 0)]
        ocr._other = lambda _n, _im, _fl, _u: [(495, 55, 565, 880, 0.92, 0)]
        ocr._rescue_dark_ogkalu = lambda *a, **k: []
        ocr._rescue_light_ogkalu = lambda *a, **k: []
        cands = ocr._candidates(page, 0.25, ocr.settings)
        # Both title and trimmed synopsis below y=130 must be kept
        self.assertEqual(len(cands), 2)
        self.assertTrue(any(c[1] >= 125 and c[3] >= 850 for c in cands))

    def test_incomplete_detected_panels_do_not_override_complete_xy_panels(self) -> None:
        from mofu.core.detectors import DetectSettings

        ocr = LocalOcr()
        ocr.furigana = False
        ocr.sfx = False
        page = Image.new("RGB", (600, 900), (255, 255, 255))
        # Draw 3 clear horizontal panels separated by clean white gutters bordered on both sides
        arr = np.asarray(page).copy()
        for y1, y2 in ((30, 270), (310, 570), (610, 870)):
            arr[y1:y2, 30:570] = 220
            arr[y1:y1 + 4, 30:570] = 20
            arr[y2 - 4:y2, 30:570] = 20
            arr[y1:y2, 30:34] = 20
            arr[y1:y2, 566:570] = 20
        page = Image.fromarray(arr)
        # 2 boxes in row 1, 1 box in row 2 (right), 1 box in row 3 (left)
        boxes = [
            (420, 60, 520, 220, 0.9),
            (60, 100, 160, 240, 0.9),
            (420, 340, 520, 520, 0.9),
            (60, 650, 160, 820, 0.9),
        ]

        def fake_detect(_im):
            # Incomplete YOLO: only 2 panels (missed row 2, merged row 1+2)
            ocr._detected_panels = [(30, 30, 570, 420), (30, 610, 570, 870)]
            return boxes, [b[:4] for b in boxes], []

        ocr._detect = fake_detect
        ocr.settings = DetectSettings(tighten=False)
        ocr._read_speech = lambda _c, _g, b, **k: f"{int(b[0])}_{int(b[1])}"
        got = ocr._read_blocks(page)
        # Complete 3-panel XY-cut keeps row 1 (420_60 -> 60_100) ahead of row 2 (420_340)
        self.assertEqual([t for t, _, _ in got], ["420_60", "60_100", "420_340", "60_650"])

    def test_narrow_vertical_box_above_wide_horizontal_line_does_not_clip_top_limit(self) -> None:
        from mofu.core.detectors import DetectSettings

        ocr = LocalOcr()
        ocr.furigana = True
        ocr.sfx = False
        page = Image.new("RGB", (600, 800), (255, 255, 255))
        boxes = [
            (80, 400, 150, 620, 0.9),   # narrow vertical box above #2, gap = 58 px (> 0.35 * 100 = 35)
            (15, 678, 560, 778, 0.9),   # wide horizontal line (bh = 100)
        ]

        def fake_detect(_im):
            ocr._detected_panels = []
            return boxes, [b[:4] for b in boxes], []

        seen_limits: dict[tuple, int | None] = {}

        def fake_furi(_im, _g, box, text, left_limit=None, right_limit=None, top_limit=None):
            seen_limits[tuple(int(v) for v in box[:4])] = top_limit
            return text

        ocr._detect = fake_detect
        ocr._read_speech = lambda _c, _g, b, **k: "萩原ダイスケ" if b[1] < 500 else "待望の単行本1巻"
        ocr._furigana = fake_furi
        ocr.settings = DetectSettings(tighten=False)
        ocr._read_blocks(page)
        self.assertIsNone(seen_limits[(15, 678, 560, 778)])

    def test_ruby_gloss_does_not_hijack_known_spots_kanji(self) -> None:
        from mofu.core import ruby

        # Unknown katakana gloss (コミックス) must not steal 巻's dictionary-confirmed spots reading (かん)
        self.assertEqual(
            ruby.attach("待望の単行本1巻", ["たいぼう コミックス かん"], lambda: "｜待望《たしぼ》の単行本1巻", lambda: [], lambda: [(0, 2), (7, 8)]),
            "｜待望《たいぼう》の単行本1｜巻《かん》",
        )
        # Genuine katakana gloss on its own spots-backed word still attaches cleanly
        self.assertEqual(
            ruby.attach("調節の習得", ["コントロール", "しゅうとく"], lambda: "調節の習得", lambda: ["コントロール", "しゅうとく"], lambda: [(0, 2), (3, 5)]),
            "｜調節《コントロール》の｜習得《しゅうとく》",
        )

    def test_read_region_upgrades_partial_single_line_horizontal_detection(self) -> None:
        import shutil
        import tempfile
        from pathlib import Path

        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        page_path = root / "p.png"
        Image.new("RGB", (1000, 600), (255, 255, 255)).save(page_path)
        ocr = LocalOcr()
        ocr.furigana = False
        ocr.sfx = False
        ocr._load_now = lambda: "CPU"
        ocr._retake_card = lambda: None
        ocr._read_blocks = lambda *_a, **_k: [("着せ替え", (0, 0, 300, 80), False)]
        ocr._read_speech = lambda *_a, **_k: "着せ替え翔ちゃん...?"
        ocr._look_again = lambda *_a: None
        ocr._candidates = lambda *_a, **_k: []
        ocr._row_quads = {}
        res = ocr._read_region_now(page_path, (100, 200, 850, 290))
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["text"], "着せ替え翔ちゃん...?")

    def test_ogkalu_vertical_expand_rejects_solid_black_border_keeps_text_ink(self) -> None:
        from mofu.core.detectors import DetectSettings

        # White page with a solid black wall directly above box y1=100, and sparse text strokes below y2=260
        arr = np.full((320, 200, 3), 255, dtype=np.uint8)
        arr[84:100, 60:140] = 0                      # solid black border (ink_frac = 1.0, outer_frac = 1.0)
        arr[262:274:2, 70:130:4] = 0                  # sparse genuine clipped strokes (ink_frac ~ 0.125, outer < 0.7)
        page = Image.fromarray(arr)

        ocr = LocalOcr()
        ocr.sfx = False
        used = DetectSettings(detector="yolo+ogkalu", conf=0.45, conf2=0.45)
        yolo_box = (60.0, 100.0, 140.0, 260.0, 0.90, 0)
        og_box = (60.0, 88.0, 140.0, 275.0, 0.92, 0)
        ocr._yolo = lambda _im, _f, _u: [yolo_box]
        ocr._other = lambda _n, _im, _f, _u: [og_box]
        ocr._rescue_dark_ogkalu = lambda *_a, **_k: []
        ocr._rescue_light_ogkalu = lambda *_a, **_k: []

        cands = ocr._candidates(page, 0.45, used)
        # Top stays clamped at 100 (solid black wall rejected); bottom expands to 275 (real strokes kept)
        self.assertEqual(cands[0][:4], (60.0, 100.0, 140.0, 275.0))

    def test_reading_order_dag_unblocks_right_box_past_barrier(self) -> None:
        from mofu.core.boxes import reading_order

        panel = (0, 0, 1000, 1000)
        a = (80, 100, 220, 240)    # left-top
        b = (80, 280, 220, 420)    # left-middle barrier
        c = (550, 140, 700, 290)   # wholly right of A and B, within max_lower
        self.assertEqual(reading_order([a, b, c], [panel]), [c, a, b])

    def test_furi_model_restarts_and_retries_once_on_http_500(self) -> None:
        import io
        import urllib.error
        from pathlib import Path

        from mofu.core.furi_model import FuriganaModel

        fm = FuriganaModel(Path("."))
        fm._last_card = "cuda"
        events: list[str] = []
        sent_sizes: list[tuple[int, int]] = []

        def fake_send(img: Image.Image, _prompt: str, _max_tokens: int) -> str:
            sent_sizes.append(img.size)
            if len(sent_sizes) == 1:
                events.append("send1")
                raise urllib.error.HTTPError("http://127.0.0.1/v1/chat/completions", 500, "err", {}, io.BytesIO(b"mtmd"))
            events.append("send2")
            return "ok"

        fm._send_once = fake_send
        fm.close = lambda: events.append("close")
        fm.start = lambda card="": events.append(f"start:{card}")
        # Large image (> 400_000 px) gets downscaled to <= 720 px on retry
        out = fm.ask(Image.new("RGB", (800, 600), (255, 255, 255)), "OCR2:", 64)
        self.assertEqual(out, "ok")
        self.assertEqual(events, ["send1", "close", "start:cuda", "send2"])
        self.assertEqual(sent_sizes[0], (800, 600))
        self.assertLessEqual(max(sent_sizes[1]), 720)

    def test_furi_model_asks_again_when_the_server_was_not_reached(self) -> None:
        import urllib.error
        from pathlib import Path
        from types import SimpleNamespace
        from unittest import mock

        from mofu.core.furi_model import FuriganaModel

        fm = FuriganaModel(Path("."))
        fm.close = lambda: self.fail("a server that is running is kept")
        tries: list[int] = []

        def fake_send(_img: Image.Image, _prompt: str, _max_tokens: int) -> str:
            tries.append(1)
            if len(tries) == 1:
                raise urllib.error.URLError("timed out")
            return "ok"

        fm._send_once = fake_send
        with mock.patch("mofu.core.furi_model._log_furi"):
            fm._process = SimpleNamespace(poll=lambda: None)
            self.assertEqual(fm.ask(Image.new("RGB", (80, 60)), "OCR2:", 64), "ok")
            self.assertEqual(len(tries), 2)
            self.assertEqual((fm.ask(Image.new("RGB", (80, 60)), "OCR2:", 64), len(tries)), ("ok", 2))     # told once already
            tries.clear()
            fm._process = SimpleNamespace(poll=lambda: 1)          # the server is gone: say so, do not ask again
            with self.assertRaises(urllib.error.URLError):
                fm.ask(Image.new("RGB", (80, 61)), "OCR2:", 64)
        self.assertEqual(len(tries), 1)
        fm._process = None

    def test_furigana_skips_2x_for_large_crop_and_caps_closer_at_720(self) -> None:
        ocr = LocalOcr()
        ocr._start_furigana = lambda: None
        ocr._furigana_used = lambda: None
        ocr._read_text = lambda _img: ""
        ocr.settings = DetectSettings(tighten=False, pad_cap=0.0)
        seen_sizes: list[tuple[int, int]] = []

        class StubFuri:
            def text(self, img: Image.Image) -> str:
                return ""

            def readings(self, img: Image.Image) -> list[str]:
                seen_sizes.append(img.size)
                return []

        ocr._furi = StubFuri()
        page = Image.new("RGB", (1000, 800), (255, 255, 255))
        gray = np.asarray(page.convert("L"), dtype=np.uint8)
        # Wide block (>= 500 px) where initial readings() returns [] -> must NOT be 2x upscaled (would be >= 1200 px)
        ocr._furigana(page, gray, (50, 100, 650, 600), "恋と呼ぶ")
        self.assertTrue(seen_sizes)
        self.assertTrue(all(max(w, h) < 1000 for w, h in seen_sizes))

        # closer() on a 545x197 block must cap the long side at 720 px
        closer_sizes: list[tuple[int, int]] = []

        class CloserFuri:
            def readings(self, img: Image.Image) -> list[str]:
                closer_sizes.append(img.size)
                return ["たいぼう コミックス かん"] if len(closer_sizes) == 1 else ["たいぼう コミックス かん"]

        ocr._furi = CloserFuri()
        ocr._furigana(page, gray, (50, 100, 585, 285), "待望の単行本1巻")
        self.assertTrue(all(max(w, h) <= 720 for w, h in closer_sizes))

    def test_rescue_light_ogkalu_pads_elongated_patch_to_square(self) -> None:
        ocr = LocalOcr()
        ocr._reader = None
        seen_patches: list[tuple[int, int]] = []

        def fake_other(_name: str, patch: Image.Image, _floor: float, _used: DetectSettings):
            seen_patches.append(patch.size)
            # Return a matching box centered in the square patch
            pw, ph = patch.size
            cy = ph // 2
            return [(40, cy - 30, pw - 40, cy + 30, 0.70, 0)]

        ocr._other = fake_other
        page = Image.new("RGB", (1000, 600), (255, 255, 255))
        cand = (100.0, 200.0, 900.0, 260.0, 0.40, 0)  # elongated horizontal box (~800x60)
        out = ocr._rescue_ogkalu(page, [cand], [], DetectSettings(conf2=0.50), dark=False, floor=0.35)
        self.assertTrue(seen_patches)
        self.assertEqual(seen_patches[0][0], seen_patches[0][1])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0][:4], cand[:4])

    def test_single_char_sfx_rescue_requires_agreement_and_confidence(self) -> None:
        from mofu.core.local_ocr import _JP_CHAR, _MARKS, weak_effect

        def should_keep(text: str, conf: float, raw: str, vlm: str, probs: list[float]) -> bool:
            stripped = _MARKS.sub("", text)
            if not weak_effect(text, conf):
                return any(c.isalpha() for c in text)
            if conf >= 0.35 and len(stripped) == 1 and _JP_CHAR.match(stripped):
                if _MARKS.sub("", raw) == stripped and _MARKS.sub("", vlm) == stripped:
                    return bool(probs) and min(probs) >= 0.85
            return False

        self.assertTrue(should_keep("す", 0.39, "す", "す", [0.89]))
        self.assertFalse(should_keep("す", 0.39, "す", "ず", [0.95]))      # hayai & VLM disagree
        self.assertFalse(should_keep("す", 0.39, "す", "す", [0.80]))      # token prob too low
        self.assertFalse(should_keep("す", 0.30, "す", "す", [0.95]))      # detector conf < 0.35
        self.assertFalse(should_keep("a", 0.39, "a", "a", [0.95]))         # non-Japanese single char

    def test_bare_kata_does_not_steal_kanji_reading_and_requires_spots(self) -> None:
        from mofu.core import ruby

        # 33.png regression: うえ belongs to 上, must NEVER be attached to クエスト
        text33 = "級が上がれば依頼料の高いクエストを受注できる上、ドロップアイテムも入手可能"
        listed33 = ["きゅう あ いらいきょう たか", "じゅちゅう うえ", "にゅうしゅ かのう"]
        out33 = ruby.attach(
            text33, listed33, lambda: text33, lambda: listed33,
            lambda: [(0, 1), (2, 3), (6, 9), (10, 11), (17, 19), (22, 23), (32, 34), (34, 36)],
        )
        self.assertNotIn("クエスト《うえ》", out33)

        # Even for a non-kanji reading, bare_kata requires spots overlapping the katakana word
        out_no_spot = ruby.attach(
            "タイムマシンを奪う", ["そいつ", "うば"], lambda: "タイムマシンを奪う",
            lambda: ["そいつ", "うば"], lambda: [(7, 8)],
        )
        self.assertNotIn("タイムマシン《そいつ》", out_no_spot)

        # 9.jpg regression: when spots overlap タイムマシン, タイムマシン《そいつ》 still attaches
        out9 = ruby.attach(
            "タイムマシンを奪う", ["そいつ", "うば"], lambda: "タイムマシンを奪う",
            lambda: ["そいつ", "うば"], lambda: [(0, 6), (7, 8)],
        )
        self.assertIn("タイムマシン《そいつ》", out9)

    def test_furigana_top_pad_uses_flat_line_ratio(self) -> None:
        ocr = LocalOcr()
        ocr._start_furigana = lambda: None
        ocr._furigana_used = lambda: None
        ocr._read_text = lambda _img: ""
        ocr.settings = DetectSettings(tighten=False, pad_cap=0.0)
        seen_heights: list[int] = []

        class StubFuri:
            def text(self, img: Image.Image) -> str:
                return ""

            def readings(self, img: Image.Image) -> list[str]:
                seen_heights.append(img.height)
                return ["かん"]

        ocr._furi = StubFuri()
        page = Image.new("RGB", (1000, 600), (255, 255, 255))
        gray = np.asarray(page.convert("L"), dtype=np.uint8)

        # Multi-line horizontal block (ratio 187/89 = 2.10 < FLAT_LINE 2.5): top_pad = pad (~7), NOT 0.6*89 (~53)
        ocr._furigana(page, gray, (100, 200, 287, 289), "漢")
        self.assertLess(seen_heights[-1], 89 + 30)

        # Single-line horizontal heading (ratio 400/80 = 5.0 >= FLAT_LINE 2.5): top_pad = int(0.6*80) = 48
        ocr._furigana(page, gray, (100, 200, 500, 280), "漢")
        self.assertGreaterEqual(seen_heights[-1], 80 + 48)

    def test_contact_padded_caps_large_block_margin(self) -> None:
        big_box = (400, 300, 1200, 900)  # short side 600; 35% = 210, must cap at 40 px
        self.assertEqual(contact_padded(big_box, [], 2000, 2000, 0.35), (360, 260, 1240, 940))
        self.assertEqual(contact_padded(big_box, [], 2000, 2000, 0.35, max_pad=24.0), (376, 276, 1224, 924))

    def test_read_split_columns_skips_multiline_horizontal_prose(self) -> None:
        ocr = LocalOcr()
        # 5 horizontal rows separated by row gaps wider than the tight inter-word column gaps
        arr = np.full((260, 420, 3), 255, dtype=np.uint8)
        for row_y in range(20, 220, 44):
            for col_x in range(20, 380, 36):
                arr[row_y:row_y + 22, col_x:col_x + 30] = 20
        crop = Image.fromarray(arr)
        called = []
        ocr._read_text = lambda _im: (called.append(1) or "should_not_split")
        self.assertEqual(ocr._read_split_columns(crop, min_cols=6), "")
        self.assertEqual(called, [])

    def test_read_horizontal_lines_reads_dense_lines_and_skips_furigana(self) -> None:
        ocr = LocalOcr()
        page = Image.new("RGB", (500, 300), (255, 255, 255))

        class StubPp:
            def __init__(self, quads):
                self._quads = quads

            def detect_quads(self, *_a, **_kw):
                return self._quads

        def rect_quad(x1: float, y1: float, x2: float, y2: float):
            return ([[x1, y1], [x2, y1], [x2, y2], [x1, y2]], 0.9, None)

        # 4 clean horizontal lines -> read top-to-bottom and join
        lines_quads = [
            rect_quad(20, 140, 400, 168),
            rect_quad(20, 20, 400, 48),
            rect_quad(20, 100, 400, 128),
            rect_quad(20, 60, 400, 88),
        ]
        ocr._ppocr_detector = lambda: StubPp(lines_quads)
        ocr._read_text = lambda im: f"[{im.height}]"
        idx = {"n": 0}

        def seq_read(_im: Image.Image) -> str:
            idx["n"] += 1
            return f"L{idx['n']}"

        ocr._read_text = seq_read
        self.assertEqual(ocr._read_horizontal_lines(page), "L1L2L3L4")

        # Taller heading row & bullet list lines insert '\n'
        toc_quads = [
            rect_quad(20, 10, 400, 56),   # height 46 >= 1.25 * 28
            rect_quad(20, 70, 400, 98),
            rect_quad(20, 110, 400, 138),
            rect_quad(20, 150, 400, 178),
        ]
        toc_texts = iter(["目次", "・項目1", "・項目2", "本文続き"])
        ocr._ppocr_detector = lambda: StubPp(toc_quads)
        ocr._read_text = lambda _im: next(toc_texts)
        self.assertEqual(ocr._read_horizontal_lines(page), "目次\n・項目1\n・項目2本文続き")

        # Horizontal block with >= 2 furigana-like tiny lines above normal lines -> return ""
        furi_quads = lines_quads + [
            rect_quad(60, 6, 120, 19),   # height 13 < 0.7 * 28, right above line at y=20
            rect_quad(60, 46, 120, 59),  # height 13 < 0.7 * 28, right above line at y=60
        ]
        ocr._ppocr_detector = lambda: StubPp(furi_quads)
        self.assertEqual(ocr._read_horizontal_lines(page), "")

    def test_read_speech_splits_expanded_heading_with_newline(self) -> None:
        ocr = LocalOcr()
        ocr.furigana = False
        crop = Image.new("RGB", (300, 140), (255, 255, 255))
        gray = np.asarray(crop.convert("L"), dtype=np.uint8)
        heights: list[int] = []

        def fake_read(im: Image.Image) -> str:
            heights.append(im.height)
            return "レオちゃん" if len(heights) == 1 else "アンナの甥。"

        ocr._read_text = fake_read
        out = ocr._read_speech(crop, gray, (0, 0, 300, 140), heading_split_y=60)
        self.assertEqual(out, "レオちゃん\nアンナの甥。")
        self.assertEqual(heights, [64, 84])

        # Dark-ground card (border dark, bright white lettering p95=255) prefers inverted reading
        dark_arr = np.zeros((140, 300, 3), dtype=np.uint8)
        dark_arr[20:40, 40:180] = 255
        dark_arr[80:110, 40:240] = 255
        dark_crop = Image.fromarray(dark_arr)
        dark_gray = np.asarray(dark_crop.convert("L"), dtype=np.uint8)
        ocr_dark = LocalOcr()
        ocr_dark.furigana = False

        def fake_scored(im: Image.Image) -> tuple[str, list[float]]:
            is_inv = float(np.asarray(im.convert("L")).mean()) > 128
            if im.height <= 64:
                return ("レオちゃん", [0.95] * 5) if is_inv else ("し才", [0.3] * 2)
            return ("アンナの甥。", [0.95] * 6) if is_inv else ("アン", [0.3] * 2)

        ocr_dark._read_scored = fake_scored
        out_dark = ocr_dark._read_speech(dark_crop, dark_gray, (0, 0, 300, 140), heading_split_y=60)
        self.assertEqual(out_dark, "レオちゃん\nアンナの甥。")

    def test_candidates_expands_horizontal_heading_past_thin_border_and_widens_x(self) -> None:
        ocr = LocalOcr()
        ocr.sfx = False
        used = DetectSettings(detector="yolo+ogkalu", conf=0.25, conf2=0.45)
        # White page with a thin 2px horizontal border at top of ogkalu box, a wider heading below it,
        # and a vertical portrait border on the far right (should be ignored by col_ink < 0.75).
        arr = np.full((300, 600, 3), 255, dtype=np.uint8)
        arr[40:42, 70:500] = 0                    # thin top border line (2 rows, >= 70% dark)
        arr[55:85, 80:460:12] = 0                 # sparse heading strokes extending left of YOLO x1=120
        arr[42:110, 496:499] = 0                  # tall vertical portrait border on right edge
        page = Image.fromarray(arr)

        yolo_box = (120.0, 110.0, 440.0, 220.0, 0.85, 0)    # tw=320 > th=110, ext_top=70 (> 0.25*110=27.5)
        og_box = (70.0, 40.0, 500.0, 225.0, 0.93, 0)        # bw=430 <= 1.35 * 320 = 432
        ocr._yolo = lambda _im, _f, _u: [yolo_box]
        ocr._other = lambda _n, _im, _f, _u: [og_box]
        ocr._rescue_dark_ogkalu = lambda *_a, **_k: []
        ocr._rescue_light_ogkalu = lambda *_a, **_k: []

        cands = ocr._candidates(page, 0.25, used)
        self.assertEqual(len(cands), 1)
        x1, y1, x2, y2 = cands[0][:4]
        self.assertEqual(y1, 42.0)                # trimmed 2px top border, kept heading
        self.assertLessEqual(x1, 80.0)            # widened left to capture heading
        self.assertLess(x2, 490.0)                # ignored tall vertical border at x=496

    def test_drop_nested_preserves_widely_separated_vertical_columns(self) -> None:
        left_col = (100, 100, 160, 600, 0.49)     # 60x500 (h/w = 8.33)
        right_col = (240, 100, 300, 600, 0.54)    # 60x500 (h/w = 8.33), gap = 80 >= 0.5*60 = 30
        outer = (95, 95, 305, 605, 0.55)          # weak outer box (< 0.70) swallowing both
        kept = drop_nested([outer, left_col, right_col])
        self.assertEqual(sorted(kept), [left_col[:4], right_col[:4]])


class TestFuriganaLookedForOnlyWhereItMayBe(unittest.TestCase):
    def test_a_plain_block_of_small_letters_is_not_asked_about(self) -> None:
        may = LocalOcr._may_have_furigana
        page = np.full((1000, 700), 255, np.uint8)
        for y in range(100, 400, 22):
            page[y:y + 16, 300:316] = 0
        self.assertFalse(may(page, ["漢" * 14, (300, 100, 316, 402)]))
        self.assertTrue(may(page, ["土屋", (300, 100, 340, 180)]))                   # large ones: theirs is no small print
        with mock.patch.object(ruby, "strips", return_value=([], [((320, 124, 328, 200), 0)])):
            self.assertTrue(may(page, ["漢" * 14, (300, 100, 316, 402)]))


class TestFixesOfV029(unittest.TestCase):
    """What 0.2.9 put right with the older models alone, which the newer code must not lose."""

    def test_a_label_over_the_corner_of_a_speech_is_kept_when_both_are_seen_apart(self) -> None:
        ocr = LocalOcr(use_gpu=False)
        speech, label = (870, 165, 1033, 378), (973, 322, 1139, 382)
        ocr._yolo = lambda image, floor, used: [(*speech, 0.9, 0)]
        ocr._rescue_dark_ogkalu = ocr._rescue_light_ogkalu = lambda *args: []
        page = Image.new("RGB", (1444, 2048), "white")

        def kept(second: list) -> list:
            ocr._other = lambda name, image, floor, used: second
            return [b[:4] for b in ocr._candidates(page, 0.1, ocr.settings)]

        self.assertEqual(kept([(855, 152, 1056, 379, 0.8, 0), (*label, 0.67, 0)]), [speech, label])
        self.assertNotIn(label, kept([(*label, 0.67, 0)]))

    def test_voicing_marks_follow_the_word_list_unless_the_print_is_seen_the_same(self) -> None:
        settle = ruby.settle_marks
        self.assertEqual(settle("｜完璧《かんべき》じゃない", lambda: "完璧じゃない"), "｜完璧《かんぺき》じゃない")
        self.assertEqual(settle("｜神道《しんどう》は", lambda: "｜神道《しんどう》は"), "｜神道《しんどう》は")
        self.assertEqual(settle("メンバー｜不足《ぶそく》", lambda: self.fail("no need to look")), "メンバー｜不足《ぶそく》")

    def test_a_small_tsu_no_word_has_is_large_where_the_larger_looks_say_so(self) -> None:
        looks = ["ろくけつしん", "ろくけつしん"]
        self.assertEqual(ruby.small_tsu("｜六楔臣《ろくけっしん》の", lambda: looks), "｜六楔臣《ろくけつしん》の")
        self.assertEqual(ruby.small_tsu("｜六楔臣《ろくけっしん》の", lambda: looks[:1]), "｜六楔臣《ろくけっしん》の")
        self.assertEqual(ruby.small_tsu("｜結婚《けっこん》", lambda: self.fail("a known word")), "｜結婚《けっこん》")

    def test_a_reading_that_fits_no_word_is_looked_at_larger(self) -> None:
        put = ruby.place_left_over
        self.assertEqual(put("｜例《たと》えばの何処かに", ["たと", "とこ"], lambda: ["たと", "どこ"]), "｜例《たと》えばの｜何処《どこ》かに")
        self.assertEqual(put("の何処かに", ["とこ"], lambda: ["とこ"]), "の何処かに")
        self.assertEqual(put("｜例《たと》えばの何処かに", ["たと"], lambda: self.fail("nothing left over")), "｜例《たと》えばの何処かに")


class PassageCutInTwo(unittest.TestCase):
    """A blurb of even columns that the first detector cut in two through one of them; the second sees it whole."""

    @staticmethod
    def _page(lefts: list[int]) -> np.ndarray:
        gray = np.full((500, 400), 255, dtype=np.uint8)
        for left in lefts:
            for top in range(50, 350, 20):
                gray[top:top + 14, left:left + 14] = 0
        return gray

    def test_even_columns_are_joined(self) -> None:
        gray = self._page([100, 127, 154, 181, 208, 235])
        halves = [(98, 48, 170, 350, 0.7, 0), (160, 48, 251, 350, 0.5, 0)]
        self.assertEqual(join_passages(gray, halves, [(90, 40, 260, 360, 0.95, 0)]), [(98, 48, 251, 350, 0.7, 0)])
        self.assertEqual(join_passages(gray, halves, []), halves)
        self.assertEqual(len(even_columns(gray, (98, 48, 251, 350))), 6)

    def test_two_speeches_stay_apart(self) -> None:
        halves = [(98, 48, 170, 350, 0.7, 0), (193, 48, 264, 350, 0.5, 0)]
        for page in (self._page([100, 127, 154, 195, 222, 249]), self._page([100, 127, 154, 181, 208, 235])):
            page[40:360, 173:175] = 0                       # the outline between two balloons
            self.assertEqual(join_passages(page, halves, [(90, 40, 270, 360, 0.95, 0)]), halves)
        self.assertEqual(join_passages(self._page([100, 127, 154, 195, 222, 249]), halves, [(90, 40, 270, 360, 0.95, 0)]), halves)

    def test_a_level_line_under_an_upright_one(self) -> None:
        spine, author, publisher = (0, 1421, 42, 1638), (3, 1424, 31, 1573), (0, 1600, 35, 1625)
        self.assertEqual(level_line_apart(spine, [publisher, author, (300, 0, 320, 90)]), [(0, 1421, 42, 1584), (0, 1588, 42, 1638)])
        self.assertEqual(level_line_apart(spine, [author, (0, 1580, 35, 1605)]), [])        # right under it
        self.assertEqual(level_line_apart(spine, [author, (3, 1600, 28, 1636)]), [])        # goes on upright

    def test_small_letters_under_the_last_column(self) -> None:
        gray = self._page([100, 127, 208, 235])
        for top in range(350, 400, 6):
            gray[top:top + 2, 106:108] = 0                  # ......
        gray[470:480, 100:110] = 0                          # something else further down
        boxes = [(94, 48, 148, 346, 0.4, 0), (202, 48, 256, 346, 0.7, 0)]
        ends = [b[3] for b in to_the_end(gray, boxes, [(90, 40, 260, 420, 0.95, 0)])]
        self.assertEqual(ends, [400, 346])


if __name__ == "__main__":
    unittest.main()
