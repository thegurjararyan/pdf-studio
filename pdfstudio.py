#!/usr/bin/env python3
"""
PDF Studio — clean, local, no BS PDF editor
Stack: Python + Tkinter + PyMuPDF
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, font
import fitz  # PyMuPDF
from PIL import Image, ImageTk, ImageDraw, ImageFont
import os
import sys
import io
import copy
import tempfile
import shutil

# ── Palette ──────────────────────────────────────────────────────────────────
BG        = "#1a1a1a"
PANEL     = "#242424"
TOOLBAR   = "#2a2a2a"
ACCENT    = "#6c63ff"
ACCENT_H  = "#8a83ff"
TEXT_P    = "#f0f0f0"
TEXT_S    = "#888888"
BORDER    = "#333333"
DANGER    = "#ff5555"
SUCCESS   = "#50fa7b"
PAGE_BG   = "#2e2e2e"

# ── Tiny SVG-style icon painter ───────────────────────────────────────────────
def make_icon(draw_fn, size=20):
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    draw_fn(d, size)
    return ImageTk.PhotoImage(img)

def icon_open(d, s):
    d.rectangle([2,6,18,16], outline=TEXT_P, width=2)
    d.polygon([2,6,8,6,10,3,18,3,18,6], fill=PANEL, outline=TEXT_P, width=1)

def icon_save(d, s):
    d.rectangle([3,2,17,18], outline=TEXT_P, width=2)
    d.rectangle([6,2,14,8], fill=PANEL, outline=TEXT_P, width=1)
    d.rectangle([5,11,15,17], fill=TEXT_S)

def icon_merge(d, s):
    d.rectangle([1,3,9,17], outline=TEXT_P, width=2)
    d.rectangle([9,3,17,17], outline=ACCENT, width=2)
    d.line([9,10,13,10], fill=ACCENT, width=2)
    d.line([11,7,13,10,11,13], fill=ACCENT, width=2)

def icon_split(d, s):
    d.rectangle([1,3,17,17], outline=TEXT_P, width=2)
    d.line([10,3,10,17], fill=ACCENT, width=2)

def icon_delete(d, s):
    d.rectangle([4,6,16,18], outline=DANGER, width=2)
    d.line([2,6,18,6], fill=DANGER, width=2)
    d.line([7,2,7,6], fill=DANGER, width=2)
    d.line([13,2,13,6], fill=DANGER, width=2)

def icon_rotate_l(d, s):
    # arc-ish
    d.arc([3,3,17,17], start=60, end=300, fill=TEXT_P, width=2)
    d.polygon([3,8,3,13,7,10], fill=TEXT_P)

def icon_rotate_r(d, s):
    d.arc([3,3,17,17], start=240, end=120, fill=TEXT_P, width=2)
    d.polygon([17,8,17,13,13,10], fill=TEXT_P)

def icon_compress(d, s):
    d.rectangle([3,2,17,18], outline=TEXT_P, width=2)
    for y in [7,10,13]:
        d.line([6,y,14,y], fill=TEXT_S, width=1)
    d.polygon([8,15,12,15,10,18], fill=ACCENT)

def icon_text(d, s):
    d.text((5,3), "T", fill=TEXT_P)
    d.line([3,17,17,17], fill=ACCENT, width=2)

def icon_sign(d, s):
    d.line([3,15,8,8,12,12,17,5], fill=ACCENT, width=2)
    d.line([3,17,17,17], fill=TEXT_S, width=1)

def icon_undo(d, s):
    d.arc([3,5,15,17], start=180, end=360, fill=TEXT_P, width=2)
    d.polygon([3,9,3,14,7,11], fill=TEXT_P)

# ── Main App ──────────────────────────────────────────────────────────────────
class PDFStudio:
    def __init__(self, root):
        self.root = root
        self.root.title("PDF Studio")
        self.root.geometry("1100x740")
        self.root.minsize(800, 600)
        self.root.configure(bg=BG)

        # State
        self.doc = None
        self.filepath = None
        self.current_page = 0
        self.page_images = []         # PhotoImage cache
        self.thumb_images = []        # thumbnail cache
        self.overlays = {}            # {page_idx: [(type, data)]}
        self.undo_stack = []
        self.zoom = 1.0
        self.mode = "normal"          # normal | addtext | sign_draw | sign_place
        self.sig_image = None         # drawn/imported signature PIL image
        self.placed_items = {}        # {page_idx: list of placed overlay widgets}
        self.drag_data = {"widget": None, "x": 0, "y": 0}
        self.status_job = None

        self._build_ui()
        self._bind_keys()

    # ── UI Construction ───────────────────────────────────────────────────────
    def _build_ui(self):
        self._build_toolbar()
        self._build_main()
        self._build_statusbar()

    def _build_toolbar(self):
        tb = tk.Frame(self.root, bg=TOOLBAR, height=56)
        tb.pack(side=tk.TOP, fill=tk.X)
        tb.pack_propagate(False)

        self.icons = {}
        icon_defs = [
            ("open",     icon_open,     "Open",     self.open_pdf),
            ("save",     icon_save,     "Save",     self.save_pdf),
            (None, None, None, None),  # divider
            ("merge",    icon_merge,    "Merge",    self.merge_pdf),
            ("split",    icon_split,    "Split",    self.split_pdf),
            ("delete",   icon_delete,   "Delete",   self.delete_page),
            ("rotate_l", icon_rotate_l, "Rot ←",   lambda: self.rotate_page(-90)),
            ("rotate_r", icon_rotate_r, "Rot →",   lambda: self.rotate_page(90)),
            (None, None, None, None),
            ("compress", icon_compress, "Compress", self.compress_pdf),
            (None, None, None, None),
            ("text",     icon_text,     "Add Text", self.start_add_text),
            ("sign",     icon_sign,     "Sign",     self.start_sign),
            (None, None, None, None),
            ("undo",     icon_undo,     "Undo",     self.undo),
        ]

        for item in icon_defs:
            key, draw_fn, label, cmd = item
            if key is None:
                sep = tk.Frame(tb, bg=BORDER, width=1)
                sep.pack(side=tk.LEFT, fill=tk.Y, padx=6, pady=10)
                continue

            ico = make_icon(draw_fn)
            self.icons[key] = ico  # keep reference

            btn_frame = tk.Frame(tb, bg=TOOLBAR, cursor="hand2")
            btn_frame.pack(side=tk.LEFT, padx=2, pady=4)

            lbl_icon = tk.Label(btn_frame, image=ico, bg=TOOLBAR)
            lbl_icon.pack()
            lbl_text = tk.Label(btn_frame, text=label, bg=TOOLBAR,
                                fg=TEXT_S, font=("Helvetica", 9))
            lbl_text.pack()

            for w in (btn_frame, lbl_icon, lbl_text):
                w.bind("<Enter>", lambda e, f=btn_frame: self._tb_hover(f, True))
                w.bind("<Leave>", lambda e, f=btn_frame: self._tb_hover(f, False))
                w.bind("<Button-1>", lambda e, c=cmd: c())

        # Right side — zoom
        zoom_frame = tk.Frame(tb, bg=TOOLBAR)
        zoom_frame.pack(side=tk.RIGHT, padx=12)
        tk.Label(zoom_frame, text="Zoom", bg=TOOLBAR, fg=TEXT_S,
                 font=("Helvetica", 9)).pack()
        zoom_inner = tk.Frame(zoom_frame, bg=TOOLBAR)
        zoom_inner.pack()
        tk.Button(zoom_inner, text="−", bg=BORDER, fg=TEXT_P, bd=0,
                  font=("Helvetica", 11), padx=6, command=self.zoom_out,
                  activebackground=ACCENT, cursor="hand2").pack(side=tk.LEFT)
        self.zoom_label = tk.Label(zoom_inner, text="100%", bg=TOOLBAR,
                                   fg=TEXT_P, font=("Helvetica", 9), width=5)
        self.zoom_label.pack(side=tk.LEFT)
        tk.Button(zoom_inner, text="+", bg=BORDER, fg=TEXT_P, bd=0,
                  font=("Helvetica", 11), padx=6, command=self.zoom_in,
                  activebackground=ACCENT, cursor="hand2").pack(side=tk.LEFT)

    def _tb_hover(self, frame, entering):
        color = BORDER if entering else TOOLBAR
        for w in frame.winfo_children():
            w.configure(bg=color)
        frame.configure(bg=color)

    def _build_main(self):
        pane = tk.PanedWindow(self.root, orient=tk.HORIZONTAL,
                              bg=BG, sashwidth=4, sashrelief=tk.FLAT)
        pane.pack(fill=tk.BOTH, expand=True)

        # ── Left: thumbnail strip ─────────────────────────────────────────
        left = tk.Frame(pane, bg=PANEL, width=180)
        left.pack_propagate(False)

        tk.Label(left, text="PAGES", bg=PANEL, fg=TEXT_S,
                 font=("Helvetica", 9, "bold"), pady=8).pack()

        self.thumb_canvas = tk.Canvas(left, bg=PANEL, bd=0,
                                      highlightthickness=0,
                                      width=170)
        thumb_scroll = tk.Scrollbar(left, orient=tk.VERTICAL,
                                    command=self.thumb_canvas.yview,
                                    bg=PANEL, troughcolor=PANEL,
                                    activebackground=ACCENT)
        self.thumb_canvas.configure(yscrollcommand=thumb_scroll.set)
        thumb_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.thumb_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.thumb_frame = tk.Frame(self.thumb_canvas, bg=PANEL)
        self.thumb_window = self.thumb_canvas.create_window(
            (0, 0), window=self.thumb_frame, anchor="nw")
        self.thumb_frame.bind("<Configure>",
            lambda e: self.thumb_canvas.configure(
                scrollregion=self.thumb_canvas.bbox("all")))
        self.thumb_canvas.bind("<Configure>",
            lambda e: self.thumb_canvas.itemconfig(
                self.thumb_window, width=e.width))

        pane.add(left, minsize=150)

        # ── Right: main page view ─────────────────────────────────────────
        right = tk.Frame(pane, bg=BG)

        self.page_canvas = tk.Canvas(right, bg=PAGE_BG, bd=0,
                                     highlightthickness=0,
                                     cursor="crosshair")
        vscroll = tk.Scrollbar(right, orient=tk.VERTICAL,
                               command=self.page_canvas.yview,
                               bg=BG, troughcolor=BG)
        hscroll = tk.Scrollbar(right, orient=tk.HORIZONTAL,
                               command=self.page_canvas.xview,
                               bg=BG, troughcolor=BG)
        self.page_canvas.configure(yscrollcommand=vscroll.set,
                                   xscrollcommand=hscroll.set)
        vscroll.pack(side=tk.RIGHT, fill=tk.Y)
        hscroll.pack(side=tk.BOTTOM, fill=tk.X)
        self.page_canvas.pack(fill=tk.BOTH, expand=True)

        self.page_canvas.bind("<Button-1>", self._canvas_click)
        self.page_canvas.bind("<MouseWheel>", self._scroll_wheel)
        self.page_canvas.bind("<Button-4>", self._scroll_wheel)
        self.page_canvas.bind("<Button-5>", self._scroll_wheel)

        pane.add(right, minsize=400)

        # Welcome label
        self.welcome = tk.Label(self.page_canvas,
            text="Drop a PDF here or click Open",
            bg=PAGE_BG, fg=TEXT_S,
            font=("Helvetica", 16))
        self.page_canvas.create_window(400, 300, window=self.welcome)

        # DnD
        self.root.drop_target_register = getattr(self.root, 'drop_target_register', None)
        self.page_canvas.bind("<ButtonRelease-1>", self._canvas_release)

    def _build_statusbar(self):
        sb = tk.Frame(self.root, bg=TOOLBAR, height=28)
        sb.pack(side=tk.BOTTOM, fill=tk.X)
        sb.pack_propagate(False)

        self.status_file = tk.Label(sb, text="No file open", bg=TOOLBAR,
                                    fg=TEXT_S, font=("Helvetica", 10),
                                    padx=12)
        self.status_file.pack(side=tk.LEFT)

        self.status_dot = tk.Label(sb, text="●", bg=TOOLBAR,
                                   fg=TOOLBAR, font=("Helvetica", 10))
        self.status_dot.pack(side=tk.LEFT)

        self.status_page = tk.Label(sb, text="", bg=TOOLBAR,
                                    fg=TEXT_S, font=("Helvetica", 10),
                                    padx=12)
        self.status_page.pack(side=tk.RIGHT)

        self.status_count = tk.Label(sb, text="", bg=TOOLBAR,
                                     fg=TEXT_S, font=("Helvetica", 10),
                                     padx=12)
        self.status_count.pack(side=tk.RIGHT)

        self.mode_label = tk.Label(sb, text="", bg=TOOLBAR,
                                   fg=ACCENT, font=("Helvetica", 10, "bold"),
                                   padx=12)
        self.mode_label.pack(side=tk.RIGHT)

    def _bind_keys(self):
        self.root.bind("<Control-o>", lambda e: self.open_pdf())
        self.root.bind("<Control-s>", lambda e: self.save_pdf())
        self.root.bind("<Control-z>", lambda e: self.undo())
        self.root.bind("<Delete>",    lambda e: self.delete_page())
        self.root.bind("<Escape>",    lambda e: self.cancel_mode())
        self.root.bind("<Left>",      lambda e: self.nav_page(-1))
        self.root.bind("<Right>",     lambda e: self.nav_page(1))

    # ── PDF Operations ────────────────────────────────────────────────────────
    def open_pdf(self, path=None):
        if not path:
            path = filedialog.askopenfilename(
                filetypes=[("PDF files", "*.pdf"), ("All files", "*.*")])
        if not path:
            return
        try:
            doc = fitz.open(path)
            self.doc = doc
            self.filepath = path
            self.current_page = 0
            self.overlays = {}
            self.undo_stack = []
            self.page_images = [None] * len(doc)
            self.thumb_images = []
            self._update_status()
            self._build_thumbnails()
            self._render_page()
        except Exception as ex:
            messagebox.showerror("Error", f"Could not open PDF:\n{ex}")

    def save_pdf(self):
        if not self.doc:
            return
        self._apply_all_overlays()
        self.doc.save(self.filepath, garbage=4, deflate=True)
        self._flash_saved()

    def save_as_pdf(self):
        if not self.doc:
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".pdf",
            filetypes=[("PDF files", "*.pdf")])
        if path:
            self._apply_all_overlays()
            self.doc.save(path, garbage=4, deflate=True)
            self.filepath = path
            self._update_status()
            self._flash_saved()

    def merge_pdf(self):
        if not self.doc:
            messagebox.showinfo("Info", "Open a PDF first.")
            return
        path = filedialog.askopenfilename(
            filetypes=[("PDF files", "*.pdf")])
        if not path:
            return
        try:
            other = fitz.open(path)
            self._push_undo("merge")
            self.doc.insert_pdf(other)
            other.close()
            self.page_images = [None] * len(self.doc)
            self._build_thumbnails()
            self._render_page()
            self._update_status()
        except Exception as ex:
            messagebox.showerror("Error", f"Merge failed:\n{ex}")

    def split_pdf(self):
        if not self.doc:
            return
        n = len(self.doc)
        dialog = SplitDialog(self.root, n)
        self.root.wait_window(dialog.top)
        if dialog.result:
            start, end = dialog.result
            try:
                new_doc = fitz.open()
                new_doc.insert_pdf(self.doc, from_page=start-1, to_page=end-1)
                path = filedialog.asksaveasfilename(
                    defaultextension=".pdf",
                    filetypes=[("PDF files", "*.pdf")])
                if path:
                    new_doc.save(path, garbage=4, deflate=True)
                    self._flash_saved()
                new_doc.close()
            except Exception as ex:
                messagebox.showerror("Error", f"Split failed:\n{ex}")

    def delete_page(self):
        if not self.doc or len(self.doc) <= 1:
            return
        self._push_undo("delete")
        self.doc.delete_page(self.current_page)
        if self.current_page >= len(self.doc):
            self.current_page = len(self.doc) - 1
        self.page_images = [None] * len(self.doc)
        self._build_thumbnails()
        self._render_page()
        self._update_status()

    def rotate_page(self, angle):
        if not self.doc:
            return
        self._push_undo("rotate")
        page = self.doc[self.current_page]
        page.set_rotation(page.rotation + angle)
        self.page_images[self.current_page] = None
        self._build_thumbnails()
        self._render_page()

    def compress_pdf(self):
        if not self.doc:
            return
        dialog = CompressDialog(self.root)
        self.root.wait_window(dialog.top)
        if dialog.result is not None:
            quality = dialog.result
            path = filedialog.asksaveasfilename(
                defaultextension=".pdf",
                filetypes=[("PDF files", "*.pdf")])
            if path:
                try:
                    # Re-save with image compression
                    tmp = tempfile.mktemp(suffix=".pdf")
                    self._apply_all_overlays()
                    self.doc.save(tmp, garbage=4, deflate=True,
                                  deflate_images=True,
                                  deflate_fonts=True)
                    # Use fitz to re-compress images
                    doc2 = fitz.open(tmp)
                    for i in range(len(doc2)):
                        pg = doc2[i]
                        img_list = pg.get_images(full=True)
                        for img_info in img_list:
                            xref = img_info[0]
                            try:
                                base_img = doc2.extract_image(xref)
                                img_bytes = base_img["image"]
                                pil_img = Image.open(io.BytesIO(img_bytes))
                                out = io.BytesIO()
                                pil_img.save(out, format="JPEG", quality=quality)
                                doc2.update_stream(xref, out.getvalue())
                            except:
                                pass
                    doc2.save(path, garbage=4, deflate=True)
                    doc2.close()
                    os.remove(tmp)
                    self._flash_saved()
                except Exception as ex:
                    messagebox.showerror("Error", f"Compress failed:\n{ex}")

    # ── Overlay: Add Text ─────────────────────────────────────────────────────
    def start_add_text(self):
        if not self.doc:
            return
        self.mode = "addtext"
        self.mode_label.configure(text="▸ Click on page to place text  [Esc to cancel]")
        self.page_canvas.configure(cursor="xterm")

    def start_sign(self):
        if not self.doc:
            return
        dialog = SignChoiceDialog(self.root)
        self.root.wait_window(dialog.top)
        if dialog.result == "draw":
            self._open_draw_dialog()
        elif dialog.result == "import":
            self._import_signature()

    def _open_draw_dialog(self):
        dialog = DrawSignatureDialog(self.root)
        self.root.wait_window(dialog.top)
        if dialog.result:
            self.sig_image = dialog.result
            self.mode = "sign_place"
            self.mode_label.configure(
                text="▸ Click on page to place signature  [Esc to cancel]")
            self.page_canvas.configure(cursor="crosshair")

    def _import_signature(self):
        path = filedialog.askopenfilename(
            filetypes=[("Images", "*.png *.jpg *.jpeg *.bmp"),
                       ("All files", "*.*")])
        if path:
            self.sig_image = Image.open(path).convert("RGBA")
            self.mode = "sign_place"
            self.mode_label.configure(
                text="▸ Click on page to place signature  [Esc to cancel]")
            self.page_canvas.configure(cursor="crosshair")

    def cancel_mode(self):
        self.mode = "normal"
        self.mode_label.configure(text="")
        self.page_canvas.configure(cursor="crosshair")

    def _canvas_click(self, event):
        if not self.doc:
            return
        cx = self.page_canvas.canvasx(event.x)
        cy = self.page_canvas.canvasy(event.y)

        # Map canvas coords to page coords
        px, py = self._canvas_to_page(cx, cy)
        if px is None:
            return

        if self.mode == "addtext":
            self._place_text_dialog(px, py, cx, cy)
        elif self.mode == "sign_place":
            self._place_signature(px, py)

    def _canvas_release(self, event):
        pass

    def _canvas_to_page(self, cx, cy):
        if not self.page_img_offset:
            return None, None
        ox, oy, pw, ph = self.page_img_offset
        px = (cx - ox) / self.zoom
        py = (cy - oy) / self.zoom
        return px, py

    def _place_text_dialog(self, px, py, cx, cy):
        dialog = TextInputDialog(self.root)
        self.root.wait_window(dialog.top)
        if dialog.result:
            text, size, color = dialog.result
            if self.current_page not in self.overlays:
                self.overlays[self.current_page] = []
            self._push_undo("overlay")
            self.overlays[self.current_page].append({
                "type": "text",
                "x": px, "y": py,
                "text": text,
                "size": size,
                "color": color
            })
            self.page_images[self.current_page] = None
            self._render_page()
        self.cancel_mode()

    def _place_signature(self, px, py):
        if self.sig_image is None:
            return
        if self.current_page not in self.overlays:
            self.overlays[self.current_page] = []
        self._push_undo("overlay")
        # Save sig as bytes
        buf = io.BytesIO()
        self.sig_image.save(buf, format="PNG")
        self.overlays[self.current_page].append({
            "type": "signature",
            "x": px, "y": py,
            "width": 150,
            "height": 60,
            "data": buf.getvalue()
        })
        self.page_images[self.current_page] = None
        self._render_page()
        self.cancel_mode()

    def _apply_all_overlays(self):
        """Burn all overlays into the PDF before saving."""
        for page_idx, items in self.overlays.items():
            if page_idx >= len(self.doc):
                continue
            page = self.doc[page_idx]
            for item in items:
                if item["type"] == "text":
                    page.insert_text(
                        (item["x"], item["y"]),
                        item["text"],
                        fontsize=item["size"],
                        color=item["color"]
                    )
                elif item["type"] == "signature":
                    rect = fitz.Rect(
                        item["x"], item["y"],
                        item["x"] + item["width"],
                        item["y"] + item["height"]
                    )
                    page.insert_image(rect, stream=item["data"])
        self.overlays = {}

    # ── Rendering ─────────────────────────────────────────────────────────────
    def _render_page(self):
        if not self.doc or self.current_page >= len(self.doc):
            return

        self.welcome.place_forget()
        page = self.doc[self.current_page]

        # Render with zoom
        mat = fitz.Matrix(self.zoom * 2, self.zoom * 2)  # 2x for retina feel
        pix = page.get_pixmap(matrix=mat, alpha=False)

        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)

        # Draw overlays on top
        if self.current_page in self.overlays:
            img = self._draw_overlays_on_image(img, page, self.overlays[self.current_page])

        self.current_photo = ImageTk.PhotoImage(img)
        self.page_canvas.delete("all")

        # Center the page
        cw = self.page_canvas.winfo_width() or 700
        ch = self.page_canvas.winfo_height() or 600
        iw, ih = img.size
        ox = max((cw - iw) // 2, 20)
        oy = 20

        self.page_img_offset = (ox, oy, iw, ih)

        # Shadow
        self.page_canvas.create_rectangle(
            ox+4, oy+4, ox+iw+4, oy+ih+4,
            fill="#111111", outline="")
        self.page_canvas.create_image(ox, oy, anchor="nw",
                                      image=self.current_photo)
        self.page_canvas.configure(
            scrollregion=(0, 0,
                          max(iw + ox*2, cw),
                          max(ih + oy*2, ch)))
        self._highlight_thumb(self.current_page)

    def _draw_overlays_on_image(self, img, page, items):
        draw = ImageDraw.Draw(img)
        scale = self.zoom * 2
        for item in items:
            if item["type"] == "text":
                x = int(item["x"] * scale)
                y = int(item["y"] * scale)
                fs = max(8, int(item["size"] * scale * 0.8))
                c = item["color"]
                color = (int(c[0]*255), int(c[1]*255), int(c[2]*255))
                try:
                    fnt = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", fs)
                except:
                    fnt = ImageFont.load_default()
                draw.text((x, y), item["text"], fill=color, font=fnt)
            elif item["type"] == "signature":
                x = int(item["x"] * scale)
                y = int(item["y"] * scale)
                w = int(item["width"] * scale)
                h = int(item["height"] * scale)
                sig = Image.open(io.BytesIO(item["data"])).convert("RGBA")
                sig = sig.resize((w, h), Image.LANCZOS)
                img.paste(sig, (x, y), sig)
        return img

    def _render_thumbnail(self, page_idx):
        page = self.doc[page_idx]
        mat = fitz.Matrix(0.2, 0.2)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        return ImageTk.PhotoImage(img)

    def _build_thumbnails(self):
        for w in self.thumb_frame.winfo_children():
            w.destroy()
        self.thumb_images = []

        for i in range(len(self.doc)):
            frame = tk.Frame(self.thumb_frame, bg=PANEL, pady=4, padx=8,
                             cursor="hand2")
            frame.pack(fill=tk.X)
            frame.page_idx = i

            try:
                photo = self._render_thumbnail(i)
            except:
                photo = None
            self.thumb_images.append(photo)

            if photo:
                lbl = tk.Label(frame, image=photo, bg=PANEL,
                               relief=tk.FLAT, bd=2)
                lbl.pack()

            num = tk.Label(frame, text=str(i+1), bg=PANEL,
                           fg=TEXT_S, font=("Helvetica", 9))
            num.pack()

            for w in (frame, lbl if photo else num, num):
                try:
                    w.bind("<Button-1>",
                           lambda e, idx=i: self._thumb_click(idx))
                except:
                    pass

        self._highlight_thumb(self.current_page)

    def _thumb_click(self, idx):
        self.current_page = idx
        self._render_page()
        self._update_status()
        self._highlight_thumb(idx)

    def _highlight_thumb(self, idx):
        for i, child in enumerate(self.thumb_frame.winfo_children()):
            for w in child.winfo_children():
                if hasattr(w, 'configure'):
                    try:
                        if isinstance(w, tk.Label) and w.cget("image"):
                            w.configure(
                                relief=tk.SOLID,
                                bd=2,
                                highlightbackground=ACCENT if i == idx else PANEL,
                                highlightthickness=2 if i == idx else 0
                            )
                    except:
                        pass
            bg = "#2e2e2e" if i == idx else PANEL
            child.configure(bg=bg)
            for w in child.winfo_children():
                try:
                    w.configure(bg=bg)
                except:
                    pass

    # ── Navigation ────────────────────────────────────────────────────────────
    def nav_page(self, delta):
        if not self.doc:
            return
        new = self.current_page + delta
        if 0 <= new < len(self.doc):
            self.current_page = new
            self._render_page()
            self._update_status()

    # ── Zoom ──────────────────────────────────────────────────────────────────
    def zoom_in(self):
        self.zoom = min(self.zoom + 0.25, 4.0)
        self.zoom_label.configure(text=f"{int(self.zoom*100)}%")
        self.page_images = [None] * (len(self.doc) if self.doc else 0)
        self._render_page()

    def zoom_out(self):
        self.zoom = max(self.zoom - 0.25, 0.25)
        self.zoom_label.configure(text=f"{int(self.zoom*100)}%")
        self.page_images = [None] * (len(self.doc) if self.doc else 0)
        self._render_page()

    def _scroll_wheel(self, event):
        if event.num == 4 or event.delta > 0:
            self.page_canvas.yview_scroll(-1, "units")
        else:
            self.page_canvas.yview_scroll(1, "units")

    # ── Undo ──────────────────────────────────────────────────────────────────
    def _push_undo(self, action):
        # Save a copy of the doc bytes
        buf = io.BytesIO()
        self.doc.save(buf)
        self.undo_stack.append({
            "action": action,
            "data": buf.getvalue(),
            "page": self.current_page,
            "overlays": copy.deepcopy(self.overlays)
        })
        if len(self.undo_stack) > 20:
            self.undo_stack.pop(0)

    def undo(self):
        if not self.undo_stack:
            return
        state = self.undo_stack.pop()
        self.doc = fitz.open(stream=state["data"], filetype="pdf")
        self.current_page = min(state["page"], len(self.doc)-1)
        self.overlays = state["overlays"]
        self.page_images = [None] * len(self.doc)
        self._build_thumbnails()
        self._render_page()
        self._update_status()

    # ── Status ────────────────────────────────────────────────────────────────
    def _update_status(self):
        if self.doc:
            name = os.path.basename(self.filepath) if self.filepath else "Untitled"
            self.status_file.configure(text=name)
            self.status_count.configure(text=f"{len(self.doc)} pages")
            self.status_page.configure(
                text=f"Page {self.current_page+1} of {len(self.doc)}")
        else:
            self.status_file.configure(text="No file open")
            self.status_count.configure(text="")
            self.status_page.configure(text="")

    def _flash_saved(self):
        self.status_dot.configure(fg=SUCCESS)
        if self.status_job:
            self.root.after_cancel(self.status_job)
        self.status_job = self.root.after(
            2000, lambda: self.status_dot.configure(fg=TOOLBAR))


# ── Dialogs ───────────────────────────────────────────────────────────────────
class BaseDialog:
    def __init__(self, parent, title, w=360, h=220):
        self.result = None
        self.top = tk.Toplevel(parent)
        self.top.title(title)
        self.top.geometry(f"{w}x{h}")
        self.top.resizable(False, False)
        self.top.configure(bg=PANEL)
        self.top.grab_set()
        self.top.transient(parent)
        # Center
        self.top.update_idletasks()
        px = parent.winfo_rootx() + parent.winfo_width()//2 - w//2
        py = parent.winfo_rooty() + parent.winfo_height()//2 - h//2
        self.top.geometry(f"{w}x{h}+{px}+{py}")

    def _btn(self, parent, text, cmd, primary=False):
        bg = ACCENT if primary else BORDER
        fg = "#ffffff" if primary else TEXT_P
        b = tk.Button(parent, text=text, bg=bg, fg=fg,
                      activebackground=ACCENT_H if primary else "#444",
                      activeforeground="#fff",
                      bd=0, padx=16, pady=6,
                      font=("Helvetica", 10),
                      cursor="hand2",
                      command=cmd)
        return b

    def _label(self, parent, text, secondary=False):
        return tk.Label(parent, text=text, bg=PANEL,
                        fg=TEXT_S if secondary else TEXT_P,
                        font=("Helvetica", 10))

    def _entry(self, parent, width=8, default=""):
        e = tk.Entry(parent, bg=BORDER, fg=TEXT_P,
                     insertbackground=TEXT_P,
                     relief=tk.FLAT, bd=4,
                     font=("Helvetica", 11),
                     width=width)
        e.insert(0, default)
        return e


class SplitDialog(BaseDialog):
    def __init__(self, parent, total):
        super().__init__(parent, "Split PDF", 340, 190)
        self.total = total

        tk.Label(self.top, text="Extract Pages", bg=PANEL, fg=TEXT_P,
                 font=("Helvetica", 13, "bold")).pack(pady=(20,8))
        tk.Label(self.top, text=f"Document has {total} pages",
                 bg=PANEL, fg=TEXT_S, font=("Helvetica", 9)).pack()

        row = tk.Frame(self.top, bg=PANEL)
        row.pack(pady=12)
        tk.Label(row, text="From", bg=PANEL, fg=TEXT_S,
                 font=("Helvetica", 10)).pack(side=tk.LEFT, padx=4)
        self.e_from = self._entry(row, 4, "1")
        self.e_from.pack(side=tk.LEFT, padx=4)
        tk.Label(row, text="to", bg=PANEL, fg=TEXT_S,
                 font=("Helvetica", 10)).pack(side=tk.LEFT, padx=4)
        self.e_to = self._entry(row, 4, str(total))
        self.e_to.pack(side=tk.LEFT, padx=4)

        btns = tk.Frame(self.top, bg=PANEL)
        btns.pack()
        self._btn(btns, "Cancel", self.top.destroy).pack(side=tk.LEFT, padx=6)
        self._btn(btns, "Extract", self._confirm, primary=True).pack(side=tk.LEFT, padx=6)

    def _confirm(self):
        try:
            s = int(self.e_from.get())
            e = int(self.e_to.get())
            if 1 <= s <= e <= self.total:
                self.result = (s, e)
                self.top.destroy()
            else:
                messagebox.showwarning("Invalid", "Check page range.", parent=self.top)
        except ValueError:
            messagebox.showwarning("Invalid", "Enter numbers.", parent=self.top)


class CompressDialog(BaseDialog):
    def __init__(self, parent):
        super().__init__(parent, "Compress PDF", 340, 200)
        self.result = None

        tk.Label(self.top, text="Compression Level", bg=PANEL, fg=TEXT_P,
                 font=("Helvetica", 13, "bold")).pack(pady=(20,6))
        tk.Label(self.top, text="Higher quality = larger file",
                 bg=PANEL, fg=TEXT_S, font=("Helvetica", 9)).pack()

        opts = tk.Frame(self.top, bg=PANEL)
        opts.pack(pady=14)

        self.quality_var = tk.IntVar(value=72)

        for label, val in [("Low", 40), ("Medium", 72), ("High", 90)]:
            f = tk.Frame(opts, bg=BORDER, padx=14, pady=10, cursor="hand2")
            f.pack(side=tk.LEFT, padx=6)
            tk.Label(f, text=label, bg=BORDER, fg=TEXT_P,
                     font=("Helvetica", 11, "bold")).pack()
            tk.Label(f, text=f"q{val}", bg=BORDER, fg=TEXT_S,
                     font=("Helvetica", 8)).pack()
            for w in (f, *f.winfo_children()):
                w.bind("<Button-1>", lambda e, v=val, frm=f: self._pick(v, frm))

        btns = tk.Frame(self.top, bg=PANEL)
        btns.pack(pady=4)
        self._btn(btns, "Cancel", self.top.destroy).pack(side=tk.LEFT, padx=6)
        self._btn(btns, "Compress", self._confirm, primary=True).pack(side=tk.LEFT, padx=6)

        self._selected_frame = None

    def _pick(self, val, frame):
        if self._selected_frame:
            self._selected_frame.configure(bg=BORDER)
            for c in self._selected_frame.winfo_children():
                c.configure(bg=BORDER)
        frame.configure(bg=ACCENT)
        for c in frame.winfo_children():
            c.configure(bg=ACCENT)
        self._selected_frame = frame
        self.quality_var.set(val)

    def _confirm(self):
        self.result = self.quality_var.get()
        self.top.destroy()


class TextInputDialog(BaseDialog):
    def __init__(self, parent):
        super().__init__(parent, "Add Text", 380, 240)

        tk.Label(self.top, text="Add Text", bg=PANEL, fg=TEXT_P,
                 font=("Helvetica", 13, "bold")).pack(pady=(16,4))

        f1 = tk.Frame(self.top, bg=PANEL)
        f1.pack(pady=4, padx=20, fill=tk.X)
        tk.Label(f1, text="Text:", bg=PANEL, fg=TEXT_S,
                 font=("Helvetica", 10), width=8, anchor="w").pack(side=tk.LEFT)
        self.e_text = tk.Entry(f1, bg=BORDER, fg=TEXT_P,
                               insertbackground=TEXT_P, relief=tk.FLAT, bd=4,
                               font=("Helvetica", 11), width=24)
        self.e_text.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.e_text.focus()

        f2 = tk.Frame(self.top, bg=PANEL)
        f2.pack(pady=4, padx=20, fill=tk.X)
        tk.Label(f2, text="Size:", bg=PANEL, fg=TEXT_S,
                 font=("Helvetica", 10), width=8, anchor="w").pack(side=tk.LEFT)
        self.e_size = self._entry(f2, 6, "12")
        self.e_size.pack(side=tk.LEFT)

        f3 = tk.Frame(self.top, bg=PANEL)
        f3.pack(pady=4, padx=20, fill=tk.X)
        tk.Label(f3, text="Color:", bg=PANEL, fg=TEXT_S,
                 font=("Helvetica", 10), width=8, anchor="w").pack(side=tk.LEFT)
        self.color_var = tk.StringVar(value="black")
        colors = [("Black", "black", (0,0,0)),
                  ("Blue",  "blue",  (0,0,0.8)),
                  ("Red",   "red",   (0.8,0,0))]
        for name, _, _ in colors:
            tk.Radiobutton(f3, text=name, variable=self.color_var,
                           value=name.lower(), bg=PANEL, fg=TEXT_P,
                           selectcolor=ACCENT, activebackground=PANEL,
                           font=("Helvetica", 9)).pack(side=tk.LEFT, padx=4)

        btns = tk.Frame(self.top, bg=PANEL)
        btns.pack(pady=8)
        self._btn(btns, "Cancel", self.top.destroy).pack(side=tk.LEFT, padx=6)
        self._btn(btns, "Place", self._confirm, primary=True).pack(side=tk.LEFT, padx=6)

        self.color_map = {"black": (0,0,0), "blue": (0,0,0.8), "red": (0.8,0,0)}

    def _confirm(self):
        text = self.e_text.get().strip()
        if not text:
            return
        try:
            size = float(self.e_size.get())
        except:
            size = 12
        color = self.color_map.get(self.color_var.get(), (0,0,0))
        self.result = (text, size, color)
        self.top.destroy()


class SignChoiceDialog(BaseDialog):
    def __init__(self, parent):
        super().__init__(parent, "Add Signature", 340, 200)

        tk.Label(self.top, text="Add Signature", bg=PANEL, fg=TEXT_P,
                 font=("Helvetica", 13, "bold")).pack(pady=(20,6))
        tk.Label(self.top, text="Choose how to create your signature",
                 bg=PANEL, fg=TEXT_S, font=("Helvetica", 9)).pack()

        opts = tk.Frame(self.top, bg=PANEL)
        opts.pack(pady=16)

        for label, icon_txt, val in [("✏  Draw", "Draw with mouse", "draw"),
                                      ("🖼  Import", "Use image file", "import")]:
            f = tk.Frame(opts, bg=BORDER, padx=20, pady=14, cursor="hand2")
            f.pack(side=tk.LEFT, padx=10)
            tk.Label(f, text=label, bg=BORDER, fg=TEXT_P,
                     font=("Helvetica", 12, "bold")).pack()
            tk.Label(f, text=icon_txt, bg=BORDER, fg=TEXT_S,
                     font=("Helvetica", 8)).pack()
            for w in (f, *f.winfo_children()):
                w.bind("<Button-1>", lambda e, v=val: self._pick(v))
            f.bind("<Enter>", lambda e, frm=f: self._hover(frm, True))
            f.bind("<Leave>", lambda e, frm=f: self._hover(frm, False))

        self._btn(tk.Frame(self.top, bg=PANEL),
                  "Cancel", self.top.destroy).pack()

    def _hover(self, frame, on):
        c = ACCENT if on else BORDER
        frame.configure(bg=c)
        for w in frame.winfo_children():
            w.configure(bg=c)

    def _pick(self, val):
        self.result = val
        self.top.destroy()


class DrawSignatureDialog(BaseDialog):
    def __init__(self, parent):
        super().__init__(parent, "Draw Signature", 440, 300)
        self.result = None
        self.last_x = None
        self.last_y = None

        tk.Label(self.top, text="Draw your signature below",
                 bg=PANEL, fg=TEXT_S, font=("Helvetica", 9)).pack(pady=(10,4))

        self.canvas = tk.Canvas(self.top, bg="#ffffff", width=400, height=180,
                                cursor="pencil", relief=tk.FLAT, bd=1,
                                highlightbackground=BORDER, highlightthickness=1)
        self.canvas.pack(padx=20)
        self.canvas.bind("<Button-1>", self._start)
        self.canvas.bind("<B1-Motion>", self._draw)
        self.canvas.bind("<ButtonRelease-1>", self._stop)

        # PIL image to draw on
        self.pil_img = Image.new("RGBA", (400, 180), (255,255,255,0))
        self.pil_draw = ImageDraw.Draw(self.pil_img)

        btns = tk.Frame(self.top, bg=PANEL)
        btns.pack(pady=8)
        self._btn(btns, "Clear", self._clear).pack(side=tk.LEFT, padx=6)
        self._btn(btns, "Cancel", self.top.destroy).pack(side=tk.LEFT, padx=6)
        self._btn(btns, "Use Signature", self._confirm, primary=True).pack(side=tk.LEFT, padx=6)

    def _start(self, e):
        self.last_x, self.last_y = e.x, e.y

    def _draw(self, e):
        if self.last_x:
            self.canvas.create_line(self.last_x, self.last_y, e.x, e.y,
                                    fill="#1a1a1a", width=2, capstyle=tk.ROUND,
                                    smooth=True)
            self.pil_draw.line([self.last_x, self.last_y, e.x, e.y],
                               fill=(10,10,20,255), width=2)
        self.last_x, self.last_y = e.x, e.y

    def _stop(self, e):
        self.last_x = self.last_y = None

    def _clear(self):
        self.canvas.delete("all")
        self.pil_img = Image.new("RGBA", (400, 180), (255,255,255,0))
        self.pil_draw = ImageDraw.Draw(self.pil_img)

    def _confirm(self):
        self.result = self.pil_img
        self.top.destroy()


# ── Entry point ───────────────────────────────────────────────────────────────
def main():
    root = tk.Tk()
    root.title("PDF Studio")

    # Taskbar icon color hack
    try:
        root.iconbitmap("")
    except:
        pass

    app = PDFStudio(root)

    # Open file from CLI arg
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        root.after(100, lambda: app.open_pdf(sys.argv[1]))

    root.mainloop()


if __name__ == "__main__":
    main()
