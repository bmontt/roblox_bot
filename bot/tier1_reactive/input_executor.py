from __future__ import annotations

from typing import TYPE_CHECKING

import pyautogui  # type: ignore[import]

if TYPE_CHECKING:
    from bot.bus.state_bus import BoundingBox

pyautogui.PAUSE = 0  # remove built-in inter-call delay

_MOVE_KEYS = ("w", "a", "s", "d")
_DEAD_ZONE = 0.1  # ignore movement vectors smaller than this magnitude


class InputExecutor:
    """Sends keyboard/mouse input to the currently focused window.

    Linux/X11 note:
        pyautogui sends events to whichever window currently has X11 focus.
        A notification or terminal stealing focus will misdirect all bot input.
        Phase 4 will add xdotool --window targeting for reliable delivery.
        Until then, ensure the Roblox/Wine window is always in the foreground.
    """

    SENSITIVITY: float = 0.5

    def release_movement(self) -> None:
        """Release all WASD keys.

        Call this in every FSM state that does NOT call move() to prevent
        keys staying held after a state transition (e.g. NAVIGATE → ENGAGE).
        """
        for k in _MOVE_KEYS:
            pyautogui.keyUp(k)

    def move(self, vector: list[float]) -> None:
        """Hold/release WASD from a normalized [-1, 1] dx/dy vector.

        Both axes are resolved on every call so no key is ever left held
        from a previous frame if the vector component crosses zero.
        """
        dx, dy = vector[0], vector[1]

        # X axis (a = left, d = right)
        if dx > _DEAD_ZONE:
            pyautogui.keyDown("d")
            pyautogui.keyUp("a")
        elif dx < -_DEAD_ZONE:
            pyautogui.keyDown("a")
            pyautogui.keyUp("d")
        else:
            pyautogui.keyUp("a")
            pyautogui.keyUp("d")

        # Y axis (w = forward, s = backward)
        if dy > _DEAD_ZONE:
            pyautogui.keyDown("w")
            pyautogui.keyUp("s")
        elif dy < -_DEAD_ZONE:
            pyautogui.keyDown("s")
            pyautogui.keyUp("w")
        else:
            pyautogui.keyUp("w")
            pyautogui.keyUp("s")

    def aim_and_shoot(self, target: BoundingBox | None) -> None:
        """Move mouse to the target's centre and left-click."""
        if target is None:
            return
        sw, sh = pyautogui.size()
        pyautogui.moveRel(
            (target.cx - sw // 2) * self.SENSITIVITY,
            (target.cy - sh // 2) * self.SENSITIVITY,
            duration=0,
        )
        pyautogui.click()

    def interact_nearest(self) -> None:
        pyautogui.press("e")

    def use_item(self, slot: int) -> None:
        pyautogui.press(str(slot))
