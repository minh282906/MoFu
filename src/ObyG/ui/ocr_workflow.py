"""OCR batch workflow, single-page Re-OCR/Region OCR workers, edit mode transitions, and export mixin."""

from __future__ import annotations

import copy
import os
from pathlib import Path
import threading
import tkinter as tk
from tkinter import filedialog, messagebox

from ObyG.core.batch_runner import (
    OcrBatchRunner,
    PageResult,
    ProgressSnapshot,
    format_progress_status,
)
from ObyG.core.config import (
    CHECKPOINTS_DIR,
    MAX_RECOMMENDED_BATCH_SIZE,
    RuntimeBatchConfig,
    build_checkpoint_path,
    clear_checkpoint,
    load_checkpoint,
    write_text_atomic,
)
from ObyG.core.editor_state import append_edit_items, renumber_edit_items
from ObyG.core.export import build_default_export_path, format_chapter_export_text
from ObyG.core.image_utils import build_page_checkpoint_keys, common_image_root
from ObyG.core.detectors import DetectSettings
from ObyG.core.local_ocr import LocalOcr
from ObyG.ui.notify import notify_if_away
from ObyG.ui.dialogs import ask_choice
from ObyG.ui.theme import BORDER, BTN_IDLE, BTN_HOVER, BTN_PRIMARY, TEXT_MAIN, TEXT_MUTED, TEXT_ON_ACCENT

PAGE_RETRIES = 1                      # a local failure rarely goes away by itself
LOCAL_CHECKPOINTS = "local"           # apart from results an online run of the same chapter left behind


def local_run_config() -> RuntimeBatchConfig:
    """The batch runner's settings for the models: one page at a time on the GPU."""
    return RuntimeBatchConfig(api_key="local", model="local", thinking_level="none", num_threads=1, supports_thinking=False)


class OcrWorkflowMixin:
    """Mixin for batch OCR orchestration, Re-OCR/Region OCR workers, and draft/final export."""

    # ================================
    # LUỒNG XỬ LÝ OCR
    # ================================
    def start_ocr_thread(self):
        if not self.image_files:
            return messagebox.showinfo("Chưa có ảnh", "Hãy chọn thư mục hoặc ảnh trước.")

        total_images = len(self.image_files)
        if total_images > MAX_RECOMMENDED_BATCH_SIZE:
            proceed = messagebox.askyesno(
                "Cảnh báo lô lớn",
                f"Bạn đang chọn {total_images} ảnh (khuyến nghị tối đa {MAX_RECOMMENDED_BATCH_SIZE} ảnh/lô). "
                "Bạn có muốn tiếp tục chạy không?",
            )
            if not proceed:
                return

        self._clear_edit_histories()
        page_keys = build_page_checkpoint_keys(self.image_files)
        checkpoint_file = build_checkpoint_path(CHECKPOINTS_DIR / LOCAL_CHECKPOINTS, common_image_root(self.image_files))
        self.active_checkpoint_file = checkpoint_file
        initial_completed_pages = None
        if checkpoint_file.exists():
            cp = load_checkpoint(checkpoint_file, on_error=self.log)
            matched_count = sum(1 for key in page_keys if key in cp.pages)
            if matched_count > 0:
                finished = matched_count == total_images
                choice = ask_choice(
                    self,
                    "Đã có kết quả cũ",
                    f"Chương này đã OCR xong {matched_count}/{total_images} ảnh ở lần chạy trước.",
                    [("Mở kết quả cũ" if finished else "Chạy tiếp phần còn lại", "resume"),
                     ("OCR lại từ đầu", "restart"), ("Quay lại", None)],
                )
                if choice is None:
                    return
                if choice == "resume":
                    initial_completed_pages = {key: cp.pages[key] for key in page_keys if key in cp.pages}
                else:
                    clear_checkpoint(checkpoint_file, on_error=self.log)

        self.is_running = True
        self.is_paused = False
        self.ocr_results.clear()
        self.original_ocr_results.clear()
        self.__dict__.pop("page_ruby", None)

        self.set_config_controls_state("disabled")
        self.btn_start.configure(state="disabled", text="Đang xử lý...", fg_color=BTN_IDLE, text_color=TEXT_MUTED)
        self.btn_pause.configure(state="normal", text="Tạm dừng", fg_color=BTN_IDLE, hover_color=BTN_HOVER, text_color=TEXT_MAIN)
        self._set_stop_button("normal")

        runtime_cfg = local_run_config()
        effective_threads = 1
        self.canvas_frame.configure(border_color=BTN_PRIMARY)
        self.progress_bar.set(0)
        self.lbl_status_main.configure(
            text=format_progress_status(0, total_images, effective_threads, None),
            text_color=TEXT_MAIN,
        )

        try:
            self.batch_runner = OcrBatchRunner(
                image_files=self.image_files,
                initial_config=runtime_cfg,
                ocr_page_fn=self._ocr_single_page,
                on_log=self.log,
                on_progress_snapshot=self._on_runner_progress_snapshot,
                on_page_completed=self._on_runner_page_completed,
                on_page_started=self._on_runner_page_started,
                on_complete=self._on_runner_complete,
                on_fatal_error=self._on_runner_fatal_error,
                checkpoint_file=checkpoint_file,
                initial_completed_pages=initial_completed_pages,
                request_delay=0.0,
                max_retry_delay=1.0,
                max_page_retries=PAGE_RETRIES,
                clear_on_complete=False,
                page_keys=page_keys,
            )
            if hasattr(self, "ensure_models_loading"):
                self.ensure_models_loading()  # shows the state meanwhile
            self.batch_runner.start()
            if hasattr(self, "_sync_page_nav"):
                self._sync_page_nav()  # no page switching while the batch runs
        except Exception as e:
            self.log(f"FATAL ERROR: {e}")
            self.reset_ui_after_ocr_fail()
            messagebox.showerror("Lỗi", str(e))

    def _engine(self) -> LocalOcr:
        """The one engine, set to the saved detector choice."""
        engine = self.__dict__.get("local_engine")
        if engine is None:
            engine = self.local_engine = LocalOcr()
        saved = self.__dict__.get("detect_saved")
        if saved is not None:
            engine.settings = DetectSettings.from_dict(saved)
        return engine

    def _ocr_single_page(self, image_path: Path, _cfg: RuntimeBatchConfig):
        return self._engine().read_page(image_path)

    def _on_runner_page_started(self, task) -> None:
        if hasattr(self, "_follow_processing"):
            self.after(0, lambda index=task.page_index: self._follow_processing(index))

    def _on_runner_page_completed(self, result: PageResult):
        runner = self.batch_runner

        def _store():
            if not self.is_running or self.batch_runner is not runner:
                return
            self.ocr_results[result.page_index] = result.items
            self.original_ocr_results[result.page_index] = copy.deepcopy(result.items)

        self.after(0, _store)

    def _on_runner_progress_snapshot(self, snap: ProgressSnapshot):
        def _update():
            if snap.total > 0:
                self.progress_bar.set(snap.completed_total / snap.total)
            if not self.is_paused and self.is_running:
                self.lbl_status_main.configure(
                    text=format_progress_status(
                        snap.completed_total,
                        snap.total,
                        snap.active_threads,
                        snap.eta_sec,
                    ),
                    text_color=TEXT_MAIN,
                )
        self.after(0, _update)

    def _on_runner_complete(self, results: dict[int, PageResult]):
        runner = self.batch_runner

        def _finish():
            if not self.is_running or self.batch_runner is not runner:
                return
            if isinstance(self, tk.Misc):
                notify_if_away(self)  # before anything of ours takes the focus
            for idx, res in results.items():
                self.ocr_results[idx] = res.items
                self.original_ocr_results[idx] = copy.deepcopy(res.items)
            self.enter_edit_mode()
            failed = [res.filename for _, res in sorted(results.items()) if res.failed]
            if failed:
                messagebox.showwarning(
                    "Có trang bị lỗi",
                    f"{len(failed)} trang chưa OCR được:\n"
                    + ", ".join(failed)
                    + "\n\nXem nhật ký để biết lý do, rồi mở từng trang và bấm \"OCR lại\".",
                )
        self.after(0, _finish)

    def _on_runner_fatal_error(self, _exc: Exception):
        self.after(0, self.reset_ui_after_ocr_fail)

    def reset_ui_after_ocr_fail(self):
        self.is_running = False
        self.is_paused = False
        self.batch_runner = None
        self.set_config_controls_state("normal")
        self.canvas_frame.configure(border_color=BORDER)
        self.btn_start.configure(state="normal", text="Bắt đầu OCR", fg_color=BTN_PRIMARY, text_color=TEXT_ON_ACCENT)
        self.btn_pause.configure(state="disabled", text="Tạm dừng", fg_color=BTN_IDLE, text_color=TEXT_MAIN)
        self._set_stop_button("disabled")
        if hasattr(self, "_sync_page_nav"):
            self._sync_page_nav()

    def _set_stop_button(self, state: str) -> None:
        button = self.__dict__.get("btn_stop")
        if button is not None:
            button.configure(state=state)

    def stop_and_review(self) -> None:
        """Stop the running batch and open the finished pages in Edit Mode, keeping the checkpoint."""
        runner = self.batch_runner
        if not self.is_running or runner is None:
            return
        if ask_choice(
            self, "Dừng OCR",
            "Dừng lô đang chạy và mở các trang đã xong?\n\n"
            "Tiến trình được giữ lại: lần sau bấm Start OCR rồi chọn \"Chạy tiếp phần còn lại\".",
            [("Dừng và xem", "stop"), ("Cứ chạy tiếp", None)],
        ) != "stop":
            return
        if self.batch_runner is not runner:
            return  # the batch ended while the question was open
        results = runner.stop()
        done = {idx: res for idx, res in results.items() if not res.failed}
        total = len(self.image_files)
        if not done:
            self.reset_ui_after_ocr_fail()
            self.lbl_status_main.configure(text="Đã dừng", text_color=TEXT_MAIN)
            self.log("⏹️ Đã dừng. Chưa có trang nào xong.")
            return
        for idx, res in done.items():
            self.ocr_results[idx] = res.items
            self.original_ocr_results[idx] = copy.deepcopy(res.items)
        self.active_checkpoint_file = None  # saving from Edit Mode must not delete the unfinished batch
        self._set_stop_button("disabled")
        self.enter_edit_mode()
        missing = [p.name for i, p in enumerate(self.image_files) if i not in done]
        self.log(f"⏹️ Đã dừng: {len(done)}/{total} trang xong. Chưa xong: {', '.join(missing) or 'không có'}")

    # ================================
    # CHUYỂN ĐỔI GIAO DIỆN EDIT
    # ================================
    def enter_edit_mode(self):
        self.is_running = False
        self.is_paused = False
        self.batch_runner = None
        self.set_config_controls_state("normal")
        self.is_edit_mode = True
        self.canvas_frame.configure(border_color=BORDER)

        self.frame_top_loader.pack_forget()
        self.frame_setup.pack_forget()
        self.frame_edit.pack(expand=True, fill="both")

        self.current_img_index = 0
        self.manual_zoom = False
        self.saved_output_path = None
        if hasattr(self, "_take_furigana"):
            for page in list(self.__dict__.get("ocr_results", {})):
                self.ocr_results[page] = self._take_furigana(page, self.ocr_results[page])
        if hasattr(self, "btn_crop_ocr"):
            self.btn_crop_ocr.configure(state="normal" if self.image_files else "disabled")
        if hasattr(self, "_sync_overlay_toggle_button"):
            self._sync_overlay_toggle_button()
        self.load_preview_image(0)
        self.populate_edit_table(0)

    # ================================
    # OCR LẠI & KHOANH VÙNG
    # ================================
    def _set_reocr_busy(self, busy: bool) -> None:
        self.is_reocr_running = busy
        state = "disabled" if busy else "normal"
        if hasattr(self, "lbl_reocr_status"):
            self.lbl_reocr_status.configure(text="Đang OCR..." if busy else "")
        for attr in (
            "btn_move_up", "btn_move_down", "btn_add_box", "btn_del_box", "btn_reset",
            "btn_reocr", "btn_save_draft", "btn_cancel_edit", "btn_done",
            "btn_crop_ocr", "btn_prev", "btn_next",
        ):
            widget = getattr(self, attr, None)
            if widget is not None:
                try:
                    widget.configure(state=state)
                except (tk.TclError, AttributeError):
                    pass
        if busy:
            for attr in ("btn_undo", "btn_redo"):
                widget = getattr(self, attr, None)
                if widget is not None:
                    widget.configure(state="disabled")
        else:
            self._update_undo_redo_buttons()
            idx = self.current_img_index
            if hasattr(self, "btn_prev"):
                self.btn_prev.configure(state="normal" if idx > 0 else "disabled")
            if hasattr(self, "btn_next"):
                self.btn_next.configure(state="normal" if idx < len(self.image_files) - 1 else "disabled")
        if hasattr(self, "_sync_overlay_toggle_button"):
            self._sync_overlay_toggle_button()
        for row in self.edit_rows:
            try:
                row["entry"].configure(state=state)
            except (tk.TclError, AttributeError):
                pass

    def trigger_reocr_current_page(self) -> None:
        if not self.is_edit_mode or self.is_reocr_running or not self.image_files:
            return
        self._run_single_page_ocr_worker(self.current_img_index, crop_box=None)

    def _run_single_page_ocr_worker(self, page_idx: int, crop_box: tuple[int, int, int, int] | None = None) -> None:
        self._flush_typing_snapshot()
        self.save_current_edit_text()
        img_path = self.image_files[page_idx]
        if hasattr(self, "ensure_models_loading"):
            self.ensure_models_loading()
        self._set_reocr_busy(True)

        def _worker() -> None:
            error: Exception | None = None
            result_items: list[dict] = []
            try:
                engine = self._engine()
                result_items = engine.read_region(img_path, crop_box) if crop_box is not None else engine.read_page(img_path)
            except Exception as exc:
                error = exc

            def _finish_on_ui() -> None:
                try:
                    if error is not None:
                        messagebox.showerror("Lỗi OCR", f"Không OCR lại được: {error}")
                        return
                    if not self.is_edit_mode or self.current_img_index != page_idx:
                        return
                    if crop_box is not None:
                        self._append_region_items(page_idx, result_items)
                    else:
                        self.ocr_results[page_idx] = renumber_edit_items(result_items)
                        self.populate_edit_table(page_idx)
                        self._record_structural_snapshot()
                finally:
                    if crop_box is not None:
                        self._exit_crop_mode()
                    self._set_reocr_busy(False)

            self.after(0, _finish_on_ui)

        threading.Thread(target=_worker, daemon=True).start()

    def _append_region_items(self, page_idx: int, found: list[dict]) -> None:
        """Add the blocks read from a hand-drawn region at the end, each keeping its own box."""
        if not found:
            messagebox.showinfo("Khoanh vùng OCR", "Không phát hiện chữ trong vùng đã chọn.")
            return
        live = self._get_live_edit_items()
        first_new = len(live)
        updated = renumber_edit_items(live + found)
        self.ocr_results[page_idx] = updated
        if len(self.edit_rows) == first_new:
            for position in range(first_new, len(updated)):
                self.add_row_ui(position, updated[position])
        else:
            self.populate_edit_table(page_idx, select_default=False)
        self.select_row(first_new, cursor_to_start=True)
        self._record_structural_snapshot()

    # ================================
    # LƯU NHÁP, XUẤT FILE & HỦY
    # ================================
    def save_draft_export(self, force_save_as: bool = False) -> bool:
        if not self.is_edit_mode or self.is_reocr_running or not self.image_files:
            return False
        self._flush_typing_snapshot()
        self.save_current_edit_text()
        chosen = None if force_save_as else self.saved_output_path or self._folder_target()
        if chosen is False:
            return False
        if chosen is None:
            default_path = self.output_file or build_default_export_path(self.image_files)
            selected = filedialog.asksaveasfilename(
                title="Lưu kết quả OCR",
                initialdir=str(default_path.parent),
                initialfile=default_path.name,
                defaultextension=".txt",
                filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
            )
            if not selected:
                return False
            chosen = Path(selected)

        if not self._write_export_file(chosen):
            return False
        if chosen != self.saved_output_path:
            self.log(f"💾 Đã lưu: {chosen}")
        self.saved_output_path = chosen
        if hasattr(self, "btn_save_draft"):
            self.btn_save_draft.configure(text="Đã lưu ✓")
            self.after(1500, lambda: self.btn_save_draft.configure(text="Lưu") if hasattr(self, "btn_save_draft") else None)
        return True

    def _write_export_file(self, target: Path) -> bool:
        try:
            content = format_chapter_export_text(
                self.image_files,
                self._export_results() if hasattr(self, "_export_results") else self.ocr_results,
            )
            write_text_atomic(target, content)
            self.output_file = target
            return True
        except Exception as exc:
            messagebox.showerror("Lỗi lưu file", str(exc))
            return False

    def _folder_target(self) -> Path | bool | None:
        """The opened folder's own file; None to ask for a name instead, False to not save at all."""
        target = self.__dict__.get("folder_output_path")
        if target is None or not target.exists():
            return target
        choice = ask_choice(
            self, "File đã tồn tại", f"Đã có file:\n{target}",
            [("Ghi đè", "replace"), ("Chọn tên khác", "rename"), ("Quay lại", None)],
        )
        if choice is None:
            return False
        return target if choice == "replace" else None

    def finish_editing(self):
        if self.is_reocr_running:
            return
        self._flush_typing_snapshot()
        self.save_current_edit_text()
        if self.saved_output_path is None:
            if not self.save_draft_export():
                return
        elif not self._write_export_file(self.saved_output_path):
            return

        if getattr(self, "active_checkpoint_file", None) is not None:
            clear_checkpoint(self.active_checkpoint_file, on_error=self.log)
            self.active_checkpoint_file = None

        messagebox.showinfo("Thành công", f"Đã lưu file: {self.output_file}")
        if self.output_file.parent.exists():
            os.startfile(self.output_file.parent)
        self.exit_edit_mode(cancelled=False)

    def cancel_editing(self) -> None:
        if self.is_reocr_running:
            return
        self._flush_typing_snapshot()
        self.save_current_edit_text()
        choice = ask_choice(
            self, "Thoát chỉnh sửa", "Bạn muốn làm gì với kết quả đang sửa?",
            [("Lưu & Đóng", "save"), ("Đóng, không lưu", "discard"), ("Quay lại", None)],
        )
        if choice == "save":
            self.finish_editing()
        elif choice == "discard":
            self.exit_edit_mode(cancelled=True)

    def exit_edit_mode(self, cancelled: bool = False):
        self.is_edit_mode = False
        self._exit_crop_mode()
        if hasattr(self, "_hide_ruby_view"):
            self._hide_ruby_view()
        self._clear_edit_histories()
        self.saved_output_path = None
        if hasattr(self, "btn_crop_ocr"):
            self.btn_crop_ocr.configure(state="disabled")
        if hasattr(self, "_sync_overlay_toggle_button"):
            self._sync_overlay_toggle_button()

        self.frame_top_loader.pack(fill="x", padx=16, pady=(16, 0), before=self.frame_controls)
        self.frame_edit.pack_forget()
        self.frame_setup.pack(expand=True, fill="both")

        self.lbl_status_main.configure(text="Sẵn sàng" if cancelled else "Hoàn tất", text_color=TEXT_MAIN)
        self.progress_bar.set(0.0 if cancelled else 1.0)
        self.btn_start.configure(state="normal", text="Bắt đầu OCR", fg_color=BTN_PRIMARY, text_color=TEXT_ON_ACCENT)
        self.btn_pause.configure(state="disabled", text="Tạm dừng", fg_color=BTN_IDLE, text_color=TEXT_MAIN)
        self._set_stop_button("disabled")
        self.load_preview_image(self.current_img_index)
