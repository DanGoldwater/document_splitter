"""Small local-only adapter around the operating system file chooser."""

from __future__ import annotations


def choose_pdf() -> str | None:
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        path = filedialog.askopenfilename(title="Choose a PDF", filetypes=[("PDF files", "*.pdf")])
        root.destroy()
        return path or None
    except Exception:
        return None
