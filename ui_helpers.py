"""Small reusable Tk interaction helpers shared by DayBlock views."""

from __future__ import annotations

import sys
import tkinter as tk


HELP_FONT = "Apple SD Gothic Neo" if sys.platform == "darwin" else "Malgun Gothic"


class HoverHelp:
    """Show transient hover help or a click-pinned, window-following popover."""

    def __init__(self, button: tk.Widget, text: str, delay_ms: int = 280, hover_lifetime_ms: int = 3000):
        self.button = button
        self.owner = button.winfo_toplevel()
        self.text = text
        self.delay_ms = delay_ms
        self.hover_lifetime_ms = hover_lifetime_ms
        self.popover: tk.Toplevel | None = None
        self.pending_id: str | None = None
        self.hide_id: str | None = None
        self.position_id: str | None = None
        self.follow_id: str | None = None
        self.pinned = False

        button.bind("<Enter>", self._schedule, add="+")
        button.bind("<Leave>", self._leave, add="+")
        button.bind("<Button-1>", self._toggle, add="+")
        button.bind("<Destroy>", self._destroy, add="+")
        self.owner.bind("<Configure>", self._owner_configured, add="+")

    def _schedule(self, _event=None) -> None:
        if self.pinned or (self.popover and self.popover.winfo_exists()):
            return
        self._cancel_pending()
        self.pending_id = self.button.after(self.delay_ms, self.show)

    def _leave(self, _event=None) -> None:
        self._cancel_pending()

    def _toggle(self, _event=None) -> str:
        self._cancel_pending()
        if self.popover and self.popover.winfo_exists() and self.pinned:
            self.pinned = False
            self.hide()
        else:
            self.pinned = True
            self._cancel_auto_hide()
            self.show()
        return "break"

    def _owner_configured(self, _event=None) -> None:
        if not self.popover or not self.popover.winfo_exists() or self.position_id:
            return
        self.position_id = self.owner.after_idle(self._position)

    def _destroy(self, _event=None) -> None:
        self.pinned = False
        self.hide()

    def _cancel_pending(self) -> None:
        if self.pending_id:
            try:
                self.button.after_cancel(self.pending_id)
            except tk.TclError:
                pass
            self.pending_id = None

    def _cancel_auto_hide(self) -> None:
        if self.hide_id:
            try:
                self.button.after_cancel(self.hide_id)
            except tk.TclError:
                pass
            self.hide_id = None

    def _position(self) -> None:
        self.position_id = None
        if not self.popover or not self.popover.winfo_exists():
            return
        self.popover.update_idletasks()
        screen_width = self.button.winfo_screenwidth()
        screen_height = self.button.winfo_screenheight()
        width = self.popover.winfo_reqwidth()
        height = self.popover.winfo_reqheight()
        x = min(self.button.winfo_rootx(), screen_width - width - 8)
        y = self.button.winfo_rooty() + self.button.winfo_height() + 6
        if y + height > screen_height - 8:
            y = self.button.winfo_rooty() - height - 6
        self.popover.geometry(f"+{max(8, x)}+{max(8, y)}")

    def _follow_owner(self) -> None:
        """Track real screen coordinates while native window move events are coalesced."""
        self.follow_id = None
        if not self.popover or not self.popover.winfo_exists():
            return
        self._position()
        self.follow_id = self.owner.after(60, self._follow_owner)

    def show(self) -> None:
        self.pending_id = None
        if self.popover and self.popover.winfo_exists():
            self._position()
            return
        popover = tk.Toplevel(self.owner)
        popover.overrideredirect(True)
        popover.transient(self.owner)
        try:
            popover.attributes("-topmost", True)
        except tk.TclError:
            pass
        label = tk.Label(
            popover,
            text=self.text,
            justify="left",
            bg="#2a2a2a",
            fg="#e4e4e4",
            highlightbackground="#4a4a4a",
            highlightthickness=1,
            padx=10,
            pady=8,
            font=(HELP_FONT, 8),
        )
        label.pack()
        self.popover = popover
        self._position()
        self.follow_id = self.owner.after(60, self._follow_owner)
        if not self.pinned:
            self._cancel_auto_hide()
            self.hide_id = self.button.after(self.hover_lifetime_ms, self.hide)

    def hide(self) -> None:
        self._cancel_pending()
        self._cancel_auto_hide()
        if self.position_id:
            try:
                self.owner.after_cancel(self.position_id)
            except tk.TclError:
                pass
            self.position_id = None
        if self.follow_id:
            try:
                self.owner.after_cancel(self.follow_id)
            except tk.TclError:
                pass
            self.follow_id = None
        if self.popover and self.popover.winfo_exists():
            self.popover.destroy()
        self.popover = None
