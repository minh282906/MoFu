"""Show every box the detector proposes on the preview, with its confidence and what the app does with it."""

from __future__ import annotations

import threading

import customtkinter as ctk

from ObyG.core.detectors import DETECTOR_LABELS, DetectSettings, recommended
from ObyG.ui.dialogs import HoverTip
from ObyG.ui.theme import (
    BG_INPUT, BORDER, BTN_HOVER, BTN_IDLE, BTN_PRIMARY, BTN_PR_HOVER, CORNER, FONT_BODY, FONT_CAPTION,
    TEXT_MAIN, TEXT_MUTED, TEXT_ON_ACCENT,
)

LABEL_SIZE = 15                 # logical pixels, scaled with the screen like the rest of the window
DEBUG_COLOURS = {"keep": "#139628", "filtered": "#E67E00", "below": "#7A7A7A"}   # sound effects are not drawn
LEGEND = "Xanh lá: app giữ · Cam: bị lọc vì lồng nhau · Xám: dưới ngưỡng conf"
# (field, label shown, what it does)
FIELDS = (
    ("conf", "conf", "Ngưỡng tin cậy: cao thì ít khung rác, dễ sót chữ"),
    ("conf2", "conf phụ", "Ngưỡng của ogkalu khi dùng \"YOLO + ogkalu bổ sung\""),
    ("iou", "iou", "Hai khung chồng nhau quá mức này thì bỏ một"),
    ("imgsz", "imgsz", "Cỡ ảnh đưa vào model, nên là bội của 32"),
    ("pad_cap", "nới cắt", "Nới mảnh ảnh đưa cho model đọc, tối đa theo cạnh ngắn (0.35 = 35%); dừng giữa đường tới khung bên"),
)


def fixed_fields(settings: DetectSettings) -> set[str]:
    """Fields the chosen model does not let you change."""
    fixed = set()
    if settings.detector != "yolo+ogkalu":
        fixed.add("conf2")
    if settings.detector == "ogkalu":
        fixed.add("imgsz")
    return fixed


class DebugBoxesMixin:
    """Mixin for the "Conf" view of the preview."""

    def toggle_debug_boxes(self) -> None:
        if not self.image_files:
            return
        self.debug_boxes = not self.__dict__.get("debug_boxes", False)
        on = self.debug_boxes
        self.btn_debug.configure(fg_color=BTN_PRIMARY if on else BTN_IDLE, text_color=TEXT_ON_ACCENT if on else TEXT_MAIN)
        if on:
            if self.__dict__.get("frame_tune") is None:
                self._build_tuning_panel()
            self._show_tuning(self._engine().settings)
            self.frame_tune.pack(before=self.canvas_frame, fill="x", padx=16, pady=(0, 8))
        else:
            self.frame_tune.pack_forget()
            self.img_canvas.delete("debug")
        self._overlay_render_key = None
        self.after(60, lambda: self.load_preview_image(self.current_img_index))  # the canvas has a new height

    def _build_tuning_panel(self) -> None:
        """Detector choice and its settings, applied to the open page without restarting."""
        self.frame_tune = ctk.CTkFrame(self.panel_left, fg_color="transparent")
        top = ctk.CTkFrame(self.frame_tune, fg_color="transparent")
        top.pack()
        self.menu_detector = ctk.CTkOptionMenu(
            top, values=list(DETECTOR_LABELS.values()), width=230, height=30, corner_radius=CORNER, fg_color=BG_INPUT,
            button_color=BTN_IDLE, button_hover_color=BTN_HOVER, text_color=TEXT_MAIN, font=FONT_BODY,
            dropdown_font=FONT_BODY, command=self._choose_detector)
        self.menu_detector.pack(side="left", padx=(0, 10))
        self.check_tighten = ctk.CTkCheckBox(top, text="Co khung sát chữ", font=FONT_BODY, text_color=TEXT_MAIN,
                                             checkbox_width=18, checkbox_height=18, command=self.apply_tuning)
        self.check_tighten.pack(side="left", padx=(0, 10))
        ctk.CTkButton(top, text="Áp dụng", width=80, height=30, corner_radius=CORNER, fg_color=BTN_PRIMARY,
                      hover_color=BTN_PR_HOVER, text_color=TEXT_ON_ACCENT, font=FONT_BODY,
                      command=self.apply_tuning).pack(side="left", padx=(0, 6))
        ctk.CTkButton(top, text="Đề xuất", width=76, height=30, corner_radius=CORNER, fg_color=BTN_IDLE,
                      hover_color=BTN_HOVER, text_color=TEXT_MAIN, font=FONT_BODY,
                      command=lambda: self._choose_detector(self.menu_detector.get())).pack(side="left")

        row = ctk.CTkFrame(self.frame_tune, fg_color="transparent")
        row.pack(pady=(6, 0))
        self.tune_entries = {}
        for name, label, hint in FIELDS:
            text = ctk.CTkLabel(row, text=label, font=FONT_CAPTION, text_color=TEXT_MUTED)
            text.pack(side="left", padx=(8, 4))
            entry = ctk.CTkEntry(row, width=58, height=28, corner_radius=CORNER, fg_color=BG_INPUT, border_color=BORDER,
                                 border_width=1, text_color=TEXT_MAIN, font=FONT_BODY)
            entry.pack(side="left")
            entry.bind("<Return>", lambda e: self.apply_tuning())
            HoverTip(text, hint)
            self.tune_entries[name] = entry
        self.lbl_debug = ctk.CTkLabel(self.frame_tune, text=LEGEND, font=FONT_CAPTION, text_color=TEXT_MUTED)
        self.lbl_debug.pack(pady=(4, 0))

    def _show_tuning(self, settings: DetectSettings) -> None:
        self.menu_detector.set(DETECTOR_LABELS[settings.detector])
        self.check_tighten.select() if settings.tighten else self.check_tighten.deselect()
        fixed = fixed_fields(settings)
        for name, entry in self.tune_entries.items():
            entry.configure(state="normal", text_color=TEXT_MAIN)
            entry.delete(0, "end")
            entry.insert(0, str(getattr(settings, name)))
            if name in fixed:
                entry.configure(state="disabled", text_color=TEXT_MUTED)

    def _choose_detector(self, label: str) -> None:
        detector = next((key for key, text in DETECTOR_LABELS.items() if text == label), "yolo")
        self._use_settings(recommended(detector))

    def apply_tuning(self) -> None:
        values = self._engine().settings.as_dict()
        values["tighten"] = bool(self.check_tighten.get())
        try:
            for name, entry in self.tune_entries.items():
                typed = entry.get().strip().replace(",", ".")
                values[name] = int(typed) if name == "imgsz" else float(typed)
            if not (0 <= values["conf"] < 1 and 0 < values["iou"] <= 1 and 0 <= values["pad_cap"] <= 1
                    and 320 <= values["imgsz"] <= 2560 and values["imgsz"] % 32 == 0):
                raise ValueError
        except ValueError:
            self.lbl_debug.configure(text="Giá trị không hợp lệ: conf và nới cắt từ 0 đến 1, imgsz là bội số của 32.",
                                     text_color=DEBUG_COLOURS["filtered"])
            return
        self._use_settings(DetectSettings(**values))

    def _use_settings(self, settings: DetectSettings) -> None:
        """From now on detect with these, both here and in OCR; redraw the open page."""
        self.detect_saved = settings.as_dict()
        self._engine()
        self.__dict__.pop("_debug_cache", None)
        self.save_settings()
        self._show_tuning(settings)
        self.lbl_debug.configure(text=LEGEND, text_color=TEXT_MUTED)
        self._draw_debug_boxes()

    def _draw_debug_boxes(self) -> None:
        """Draw the current page's candidates, asking the model for them the first time."""
        if not self.__dict__.get("debug_boxes") or not self.__dict__.get("preview_meta"):
            return
        canvas = self.img_canvas
        canvas.delete("debug")
        scale = float(ctk.ScalingTracker.get_widget_scaling(canvas))  # a plain canvas is not scaled for us
        font = ("Segoe UI", -round(LABEL_SIZE * scale), "bold")      # negative: size in pixels
        line, pad = max(1, round(scale)), round(2 * scale)
        if self.__dict__.get("is_running") is True and not self.__dict__.get("is_paused"):
            return  # the batch has the models
        path = self.image_files[self.current_img_index]
        engine = self._engine()
        cache = self.__dict__.setdefault("_debug_cache", {})
        found = cache.get((path, engine.settings))
        if found is None:
            self._ask_for_candidates(path, engine)
            canvas.create_text(canvas.canvasx(12), canvas.canvasy(12), anchor="nw", text="Đang dò khung...",
                               fill=DEBUG_COLOURS["keep"], font=font, tags="debug")
            return
        if isinstance(found, str):
            canvas.create_text(canvas.canvasx(12), canvas.canvasy(12), anchor="nw", text=found, width=360 * scale,
                               fill=DEBUG_COLOURS["filtered"], font=font, tags="debug")
            return
        (left, top), (width, height) = self.preview_meta["offset"], self.preview_meta["displayed_size"]
        page_width, page_height = self.preview_meta["orig_size"]
        # least certain first, so the boxes that matter end up on top
        shown = [i for i in found if i["state"] in DEBUG_COLOURS]
        for item in sorted(shown, key=lambda i: (i["state"] == "keep", i["conf"])):
            x1, y1, x2, y2 = item["box"]
            box = (left + x1 / page_width * width, top + y1 / page_height * height,
                   left + x2 / page_width * width, top + y2 / page_height * height)
            colour = DEBUG_COLOURS[item["state"]]
            canvas.create_rectangle(*box, outline=colour, width=line * (2 if item["state"] == "keep" else 1), tags="debug")
            label = canvas.create_text(box[0] + pad, box[1] - pad, anchor="sw",
                                       text=f"{item['conf']:.2f}", fill="white", font=font, tags="debug")
            x1, y1, x2, y2 = canvas.bbox(label)
            behind = canvas.create_rectangle(x1 - pad, y1, x2 + pad, y2, fill=colour, outline=colour, tags="debug")
            canvas.tag_lower(behind, label)

    def _ask_for_candidates(self, path, engine) -> None:
        asked = self.__dict__.setdefault("_debug_asked", set())
        key = (path, engine.settings)
        if key in asked:
            return
        asked.add(key)

        def work() -> None:
            try:
                answer = engine.inspect(path)
            except Exception as exc:
                answer = f"Không dò được khung: {exc}"

            def show() -> None:
                asked.discard(key)
                self.__dict__.setdefault("_debug_cache", {})[key] = answer
                if self.image_files and self.image_files[self.current_img_index] == path:
                    self._draw_debug_boxes()

            self.after(0, show)

        threading.Thread(target=work, daemon=True).start()
