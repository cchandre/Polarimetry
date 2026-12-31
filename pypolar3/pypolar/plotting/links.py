"""Synchronized zoom/pan manager for related Matplotlib image figures."""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, List, Tuple


class FigureLinkManager:
    """Link ``xlim``/``ylim`` across image axes belonging to the same stack group.

    Works identically for floating pyplot windows and docked ``Figure`` canvases,
    with zero Qt dependency.
    """

    def __init__(self, *, enabled: bool = True) -> None:
        self._enabled: bool = bool(enabled)
        self._groups: Dict[Tuple[Any, ...], List[Any]] = defaultdict(list)
        self._ax_to_group: Dict[int, Tuple[Any, ...]] = {}
        self._cids: Dict[int, List[Tuple[Any, int]]] = {}
        self._syncing: bool = False

    @property
    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)

    def register(self, group_key: Tuple[Any, ...], ax: Any) -> None:
        """Register image axes ``ax`` in link group ``group_key``."""
        ax_id = id(ax)
        if ax_id in self._ax_to_group:
            self.unregister_axes(ax)
        self._groups[group_key].append(ax)
        self._ax_to_group[ax_id] = group_key
        cids: List[Tuple[Any, int]] = []
        callbacks = getattr(ax, "callbacks", None)
        if callbacks is not None:
            cids.append(
                (callbacks, callbacks.connect("xlim_changed", self._on_limits_changed))
            )
            cids.append(
                (callbacks, callbacks.connect("ylim_changed", self._on_limits_changed))
            )
        fig = getattr(ax, "figure", None)
        canvas = getattr(fig, "canvas", None)
        if canvas is not None and hasattr(canvas, "mpl_connect"):
            close_cid = canvas.mpl_connect(
                "close_event", lambda _ev, target=ax: self.unregister_axes(target)
            )
            cids.append((canvas, close_cid))
        self._cids[ax_id] = cids

    def unregister_axes(self, ax: Any) -> None:
        """Remove ``ax`` from its link group and disconnect its callbacks."""
        ax_id = id(ax)
        group_key = self._ax_to_group.pop(ax_id, None)
        if group_key is not None and group_key in self._groups:
            self._groups[group_key] = [
                member for member in self._groups[group_key] if id(member) != ax_id
            ]
            if not self._groups[group_key]:
                del self._groups[group_key]
        for owner, cid in self._cids.pop(ax_id, ()):
            try:
                if hasattr(owner, "disconnect"):
                    owner.disconnect(cid)
                elif hasattr(owner, "mpl_disconnect"):
                    owner.mpl_disconnect(cid)
            except Exception:
                pass

    def unregister_figure(self, fig: Any) -> None:
        """Unregister every axes belonging to ``fig``."""
        for ax in list(getattr(fig, "axes", ())):
            self.unregister_axes(ax)

    def clear(self) -> None:
        """Unregister all tracked axes."""
        for members in list(self._groups.values()):
            for ax in list(members):
                self.unregister_axes(ax)
        self._groups.clear()
        self._ax_to_group.clear()
        self._cids.clear()

    def group_members(self, group_key: Tuple[Any, ...]) -> List[Any]:
        return list(self._groups.get(group_key, ()))

    def _on_limits_changed(self, source_ax: Any) -> None:
        if not self._enabled or self._syncing:
            return
        group_key = self._ax_to_group.get(id(source_ax))
        if group_key is None:
            return
        xlim = tuple(source_ax.get_xlim())
        ylim = tuple(source_ax.get_ylim())
        self._syncing = True
        try:
            for peer in list(self._groups.get(group_key, ())):
                if peer is source_ax:
                    continue
                try:
                    changed = False
                    if tuple(peer.get_xlim()) != xlim:
                        peer.set_xlim(xlim, emit=False)
                        changed = True
                    if tuple(peer.get_ylim()) != ylim:
                        peer.set_ylim(ylim, emit=False)
                        changed = True
                    if changed:
                        try:
                            from pypolar.plotting.figures import (
                                refresh_scale_bar_if_attached,
                            )

                            refresh_scale_bar_if_attached(peer)
                        except Exception:
                            pass
                        fig = getattr(peer, "figure", None)
                        canvas = getattr(fig, "canvas", None)
                        if canvas is not None:
                            canvas.draw_idle()
                except Exception:
                    self.unregister_axes(peer)
        finally:
            self._syncing = False
