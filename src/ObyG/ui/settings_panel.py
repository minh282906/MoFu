"""Setup panel: model state, run controls, theme, log, and input loading."""

from __future__ import annotations

from dataclasses import replace
import threading
import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk

from ObyG.core.config import (
    CONFIG_FILE,
    DEFAULT_THEME,
    MAX_LOG_LINES,
    THEME_DARK,
    THEME_LIGHT,
    load_config,
    normalize_theme,
    save_config,
)
from ObyG.core.export import build_default_export_path, folder_export_path
from ObyG.core.image_utils import build_image_filedialog_pattern, collect_image_files
from ObyG.ui.dialogs import HoverTip
from ObyG.ui.ocr_workflow import local_run_config
from ObyG.ui.theme import (
    BG_INPUT,
    BG_PANEL,
    BORDER,
    BTN_HOVER,
    BTN_IDLE,
    BTN_PRIMARY,
    BTN_PR_HOVER,
    CORNER,
    CORNER_PANEL,
    CORNER_SM,
    FONT_BODY,
    FONT_BUTTON,
    FONT_CAPTION,
    FONT_FAMILY_UI,
    FONT_MONO,
    FONT_TITLE,
    LOG_COLOR_ERROR,
    LOG_COLOR_MUTED,
    LOG_COLOR_SUCCESS,
    LOG_COLOR_WARN,
    STATUS_WARN,
    TEXT_MAIN,
    TEXT_MUTED,
    TEXT_ON_ACCENT,
    resolve_color,
)


def classify_log_level(message: str) -> str:
    """Classify a log line into 'error', 'warn', 'success', 'muted', or 'info'."""
    text = str(message or "")
    if "FATAL" in text or "❌" in text:
        return "error"
    if "⚠️" in text:
        return "warn"
    if "✓" in text or "✅" in text:
        return "success"
    if "⏳" in text:
        return "muted"
    return "info"


class SettingsPanelMixin:
    """Mixin for the setup panel, logging, and file/folder loading."""

    # ---------------------------------------------------------
    # PANEL BÊN PHẢI: CẤU HÌNH & LOG
    # ---------------------------------------------------------
    def setup_right_panel(self):
        self.panel_right = ctk.CTkFrame(self, fg_color="transparent")
        self.panel_right.grid(row=0, column=1, padx=(8, 16), pady=16, sticky="nsew")

        self.frame_setup = ctk.CTkFrame(self.panel_right, fg_color="transparent")
        self.frame_setup.pack(expand=True, fill="both")

        self.frame_setup_header = ctk.CTkFrame(self.frame_setup, fg_color="transparent")
        self.frame_setup_header.pack(fill="x", pady=(0, 12))
        self.lbl_title_right = ctk.CTkLabel(self.frame_setup_header, text="Xử lý", font=FONT_TITLE, text_color=TEXT_MAIN)
        self.lbl_title_right.pack(side="left")
        self.btn_theme = ctk.CTkButton(
            self.frame_setup_header,
            text="☀ Sáng",
            width=84,
            height=28,
            corner_radius=CORNER,
            fg_color=BTN_IDLE,
            hover_color=BTN_HOVER,
            border_width=1,
            border_color=BORDER,
            text_color=TEXT_MAIN,
            font=FONT_CAPTION,
            command=self.toggle_theme,
        )
        self.btn_theme.pack(side="right")
        HoverTip(self.btn_theme, "Chuyển giao diện Sáng / Tối")

        # What reads the pages: nothing to set up, so only its state is shown.
        self.frame_models = ctk.CTkFrame(self.frame_setup, fg_color=BG_PANEL, corner_radius=CORNER_PANEL, border_width=1, border_color=BORDER)
        self.frame_models.pack(fill="x", pady=(0, 12))
        self.lbl_models_title = ctk.CTkLabel(self.frame_models, text="Nhận diện ngay trên máy", font=FONT_TITLE, text_color=TEXT_MAIN)
        self.lbl_models_title.pack(anchor="w", padx=16, pady=(12, 0))
        self.lbl_models_hint = ctk.CTkLabel(self.frame_models, text="Không cần mạng hay API key. Đọc chữ Nhật và Anh, chưa đọc furigana.", font=FONT_CAPTION, text_color=TEXT_MUTED, justify="left")
        self.lbl_models_hint.pack(anchor="w", padx=16)
        self.lbl_models_state = ctk.CTkLabel(self.frame_models, text="Đang nạp model...", font=FONT_BODY, text_color=TEXT_MUTED, justify="left", wraplength=460)
        self.lbl_models_state.pack(anchor="w", padx=16, pady=(8, 12))
        self.btn_load = ctk.CTkButton(
            self.frame_models, text="Nạp model", width=120, height=32, corner_radius=CORNER, fg_color=BTN_PRIMARY,
            hover_color=BTN_PR_HOVER, text_color=TEXT_ON_ACCENT, font=FONT_BUTTON, command=self.preload_models)

        self.frame_control = ctk.CTkFrame(self.frame_setup, fg_color=BG_PANEL, corner_radius=CORNER_PANEL, border_width=1, border_color=BORDER)
        self.frame_control.pack(fill="x", pady=(0, 12))

        self.frame_action = ctk.CTkFrame(self.frame_control, fg_color="transparent")
        self.frame_action.pack(fill="x", padx=16, pady=(16, 10))

        self.btn_start = ctk.CTkButton(self.frame_action, text="Bắt đầu OCR", height=38, width=128, corner_radius=CORNER,
                                       fg_color=BTN_PRIMARY, hover_color=BTN_PR_HOVER, text_color=TEXT_ON_ACCENT, font=FONT_TITLE, command=self.start_ocr_thread)
        self.btn_start.pack(side="left")

        # NÚT TẠM DỪNG / TIẾP TỤC
        self.btn_pause = ctk.CTkButton(self.frame_action, text="Tạm dừng", height=38, width=104, corner_radius=CORNER,
                                       fg_color=BTN_IDLE, hover_color=BTN_HOVER, border_width=1, border_color=BORDER,
                                       text_color=TEXT_MAIN, font=FONT_BUTTON, command=self.toggle_pause, state="disabled")
        self.btn_pause.pack(side="left", padx=(8, 0))

        self.btn_stop = ctk.CTkButton(self.frame_action, text="Dừng", height=38, width=84, corner_radius=CORNER,
                                      fg_color=BTN_IDLE, hover_color=BTN_HOVER, border_width=1, border_color=BORDER,
                                      text_color=TEXT_MAIN, font=FONT_BUTTON, command=self.stop_and_review, state="disabled")
        self.btn_stop.pack(side="left", padx=(8, 0))

        self.lbl_file_count = ctk.CTkLabel(self.frame_action, text="Số ảnh: 0", text_color=TEXT_MUTED, font=FONT_BODY)
        self.lbl_file_count.pack(side="right")

        self.frame_progress = ctk.CTkFrame(self.frame_control, fg_color="transparent")
        self.frame_progress.pack(fill="x", padx=16, pady=(0, 16))

        self.lbl_status_main = ctk.CTkLabel(self.frame_progress, text="Sẵn sàng", text_color=TEXT_MUTED, font=FONT_CAPTION)
        self.lbl_status_main.pack(anchor="w", pady=(0, 4))

        self.progress_bar = ctk.CTkProgressBar(self.frame_progress, height=6, corner_radius=CORNER_SM, progress_color=BTN_PRIMARY, fg_color=BG_INPUT)
        self.progress_bar.pack(fill="x")
        self.progress_bar.set(0)

        self.frame_log_header = ctk.CTkFrame(self.frame_setup, fg_color="transparent")
        self.frame_log_header.pack(fill="x", pady=(0, 6))
        self.lbl_log_title = ctk.CTkLabel(self.frame_log_header, text="NHẬT KÝ XỬ LÝ", font=(FONT_FAMILY_UI, 11, "bold"), text_color=TEXT_MUTED)
        self.lbl_log_title.pack(side="left")
        self.btn_clear_log = ctk.CTkButton(
            self.frame_log_header,
            text="Xóa",
            width=54,
            height=26,
            corner_radius=CORNER,
            fg_color=BTN_IDLE,
            hover_color=BTN_HOVER,
            text_color=TEXT_MAIN,
            font=FONT_CAPTION,
            command=self.clear_log,
        )
        self.btn_clear_log.pack(side="right")
        self.btn_copy_log = ctk.CTkButton(
            self.frame_log_header,
            text="Sao chép log",
            width=92,
            height=26,
            corner_radius=CORNER,
            fg_color=BTN_IDLE,
            hover_color=BTN_HOVER,
            text_color=TEXT_MAIN,
            font=FONT_CAPTION,
            command=self.copy_log_to_clipboard,
        )
        self.btn_copy_log.pack(side="right", padx=(0, 6))

        self.textbox = ctk.CTkTextbox(self.frame_setup, font=FONT_MONO, fg_color=BG_INPUT, corner_radius=CORNER_PANEL, border_width=1, border_color=BORDER, text_color=TEXT_MAIN, state="disabled")
        self.textbox.pack(expand=True, fill="both")
        self._configure_log_tags()

    # ================================
    # XỬ LÝ TẠM DỪNG / TIẾP TỤC
    # ================================
    def set_config_controls_state(self, state):
        """Inputs cannot change while a batch runs."""
        for name in ("btn_select_folder", "btn_select_images"):
            button = self.__dict__.get(name)
            if button is not None:
                button.configure(state=state)

    def _export_furigana_selected(self) -> bool:
        return False  # the on-device reader gives no furigana

    def show_models_state(self, error: str | None = None) -> None:
        """One line saying where the models stand, with the load button only when there is something to load."""
        engine = self.__dict__.get("local_engine")
        offer = False
        if self.__dict__.get("models_loading"):
            text, colour = "Đang nạp model...", TEXT_MUTED
        elif error:
            text, colour, offer = f"Không nạp được model. {error}", LOG_COLOR_ERROR, True
        elif engine is not None and engine.ready:
            where = "bằng CPU" if engine.device_name == "CPU" else f"dò khung trên {engine.device_name}, đọc chữ trên CPU"
            text, colour = f"Sẵn sàng: {where}.", LOG_COLOR_SUCCESS
        else:
            text, colour, offer = "Chưa nạp. Bấm \"Nạp model\", hoặc cứ bắt đầu OCR để app tự nạp.", STATUS_WARN, True
        self.lbl_models_state.configure(text=text, text_color=colour)
        if offer:
            self.btn_load.pack(anchor="w", padx=16, pady=(0, 12))
        else:
            self.btn_load.pack_forget()

    def ensure_models_loading(self) -> None:
        engine = self._engine()
        if not engine.ready:
            self.preload_models()

    def preload_models(self) -> None:
        """Load the models in the background, one load at a time."""
        if self.__dict__.get("models_loading"):
            return
        engine = self._engine()
        self.models_loading = True
        self.show_models_state()

        def done(error: str | None) -> None:
            self.models_loading = False
            self.show_models_state(error)

        def work() -> None:
            try:
                engine.load()
            except Exception as exc:
                message = str(exc)
                self.log(f"❌ Không nạp được model: {message}")
                self.after(0, done, message)
                return
            self.after(0, done, None)

        threading.Thread(target=work, daemon=True).start()

    def toggle_pause(self):
        if not self.is_running or self.batch_runner is None:
            return
        if not self.is_paused:
            self.batch_runner.pause()
            self.is_paused = True
            self.btn_pause.configure(text="Tiếp tục", fg_color=BTN_PRIMARY, hover_color=BTN_PR_HOVER, text_color=TEXT_ON_ACCENT)
            self.lbl_status_main.configure(text="Đang tạm dừng", text_color=STATUS_WARN)
            self.log("⏸️ Đã tạm dừng.")
        else:
            self.is_paused = False
            self.btn_pause.configure(text="Tạm dừng", fg_color=BTN_IDLE, hover_color=BTN_HOVER, text_color=TEXT_MAIN)
            self.lbl_status_main.configure(text="Đang xử lý...", text_color=TEXT_MAIN)
            self.log("▶️ Chạy tiếp.")
            self.batch_runner.resume(local_run_config())
        if hasattr(self, "_sync_page_nav"):
            self._sync_page_nav()

    # ================================
    # QUẢN LÝ CẤU HÌNH & LOG
    # ================================
    def load_settings(self):
        saved = load_config(CONFIG_FILE, on_error=self.log)
        self.detect_saved = dict(saved.detect)
        self.apply_theme(saved.theme, persist=False)

    def save_settings(self):
        # only these two are ours; the rest of the file (shared with the online version) is kept as it is
        saved = load_config(CONFIG_FILE, on_error=self.log)
        theme = normalize_theme(getattr(self, "theme_mode", DEFAULT_THEME))
        detect = self.__dict__.get("detect_saved", saved.detect)
        save_config(CONFIG_FILE, replace(saved, theme=theme, detect=detect), on_error=self.log)

    def apply_theme(self, mode: str, persist: bool = False) -> None:
        target = normalize_theme(mode)
        self.theme_mode = target
        ctk.set_appearance_mode("Light" if target == THEME_LIGHT else "Dark")
        if hasattr(self, "btn_theme"):
            self.btn_theme.configure(text="🌙 Tối" if target == THEME_LIGHT else "☀ Sáng")
        img_canvas = getattr(self, "img_canvas", None)
        if img_canvas is not None:
            try:
                img_canvas.configure(bg=resolve_color(BG_INPUT, target))
                img_canvas.itemconfigure("placeholder", fill=resolve_color(TEXT_MUTED, target))
            except (tk.TclError, AttributeError):
                pass
        self._configure_log_tags()
        ruby_canvas = self.__dict__.get("ruby_canvas")
        if ruby_canvas is not None:
            try:
                ruby_canvas.configure(bg=resolve_color(BG_INPUT, target))
                if self.__dict__.get("ruby_view_visible"):
                    self.refresh_ruby_view()
            except (tk.TclError, AttributeError):
                pass
        indicator = getattr(self, "_drag_indicator", None)
        if indicator is not None:
            try:
                if indicator.winfo_exists():
                    indicator.configure(bg=resolve_color(BTN_PRIMARY, target))
            except (tk.TclError, AttributeError):
                pass
        if persist:
            self.save_settings()

    def toggle_theme(self) -> None:
        current = getattr(self, "theme_mode", DEFAULT_THEME)
        next_mode = THEME_LIGHT if current == THEME_DARK else THEME_DARK
        self.apply_theme(next_mode, persist=True)

    def _configure_log_tags(self) -> None:
        inner = getattr(self.textbox, "_textbox", None)
        if inner is None:
            return
        mode = getattr(self, "theme_mode", None)
        try:
            inner.tag_configure("success", foreground=resolve_color(LOG_COLOR_SUCCESS, mode))
            inner.tag_configure("warn", foreground=resolve_color(LOG_COLOR_WARN, mode))
            inner.tag_configure("error", foreground=resolve_color(LOG_COLOR_ERROR, mode))
            inner.tag_configure("muted", foreground=resolve_color(LOG_COLOR_MUTED, mode))
            inner.tag_configure("info", foreground=resolve_color(TEXT_MAIN, mode))
        except (tk.TclError, AttributeError):
            pass

    def copy_log_to_clipboard(self) -> None:
        try:
            content = self.textbox.get("1.0", "end-1c").strip()
            self.clipboard_clear()
            if content:
                self.clipboard_append(content)
            if hasattr(self, "btn_copy_log"):
                self.btn_copy_log.configure(text="Đã copy ✓")
                self.after(1500, lambda: self.btn_copy_log.configure(text="Sao chép log") if hasattr(self, "btn_copy_log") else None)
        except (tk.TclError, AttributeError):
            pass

    def clear_log(self) -> None:
        self.textbox.configure(state="normal")
        self.textbox.delete("1.0", tk.END)
        self.textbox.configure(state="disabled")

    def _append_log(self, message, clear=False):
        self.textbox.configure(state="normal")
        if clear:
            self.textbox.delete("1.0", tk.END)
        tag = classify_log_level(message)
        inner = getattr(self.textbox, "_textbox", None)
        if inner is not None:
            inner.insert(tk.END, message + "\n", (tag,))
        else:
            self.textbox.insert(tk.END, message + "\n")
        total_lines = int(self.textbox.index("end-1c").split(".")[0])
        if total_lines > MAX_LOG_LINES:
            excess = total_lines - MAX_LOG_LINES
            self.textbox.delete("1.0", f"{excess + 1}.0")
        self.textbox.see(tk.END)
        self.textbox.configure(state="disabled")

    def log(self, message, clear=False):
        if threading.current_thread() is threading.main_thread():
            self._append_log(message, clear=clear)
        else:
            self.after(0, lambda m=message, c=clear: self._append_log(m, clear=c))

    # ================================
    # XỬ LÝ DỮ LIỆU ĐẦU VÀO
    # ================================
    def handle_drop(self, event):
        if self.is_running or self.is_edit_mode:
            return
        paths = self.tk.splitlist(event.data)
        self.process_input_paths(paths)

    def select_folder(self):
        if self.is_running or self.is_edit_mode:
            return
        folder_path = filedialog.askdirectory(title="Chọn thư mục")
        if folder_path:
            self.process_input_paths([folder_path])

    def select_images(self):
        if self.is_running or self.is_edit_mode:
            return
        file_paths = filedialog.askopenfilenames(
            title="Chọn ảnh",
            filetypes=[("Images", build_image_filedialog_pattern())],
        )
        if file_paths:
            self.process_input_paths(file_paths)

    def process_input_paths(self, paths):
        extracted_files = collect_image_files(paths)
        if not extracted_files:
            return

        self.image_files = extracted_files
        self.current_img_index = 0
        self.ocr_results.clear()
        self.original_ocr_results.clear()
        self.output_file = build_default_export_path(self.image_files)
        self.folder_output_path = folder_export_path(paths, self.image_files)
        self.saved_output_path = None
        self.active_checkpoint_file = None
        self.manual_zoom = False

        self.lbl_file_count.configure(text=f"Số ảnh: {len(self.image_files)}", text_color=TEXT_MAIN)
        self.progress_bar.set(0)
        self.lbl_status_main.configure(text="Sẵn sàng xử lý", text_color=TEXT_MUTED)

        self.log(f"📁 Đã mở {len(self.image_files)} ảnh.", clear=True)
        self.load_preview_image(0)
