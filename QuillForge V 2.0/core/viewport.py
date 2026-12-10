"""Dynamic resolution scaler and bidirectional screen-to-virtual coordinate mapper.

Single Responsibility:
    Upscales low-resolution virtual surfaces (such as the ``384x256`` world map
    or ``640x360`` CRT terminal) onto the physical display window with aspect-ratio-
    preserving letterboxing/pillarboxing, and projects high-resolution window
    cursor coordinates back into 1:1 virtual canvas space.

Architecture & Coupling:
    - Stateless with respect to virtual canvas dimensions: queries
      ``virtual_surface.get_size()`` dynamically per call so individual scenes
      and subsystems can own their native resolutions without reconfiguring the
      viewport or risking stale cached scale factors on window resize.
    - EventBus Subscriptions: None.
    - EventBus Emissions: None.

Dependencies:
    - Standard library: ``typing``
    - Third-party: ``pygame``
"""

from __future__ import annotations

from typing import Tuple

import pygame


class ViewportManager:
    """Dynamic Viewport Manager.

    Scales virtual surfaces (such as a ``384x256`` room map or ``640x360`` CRT
    terminal) to fit the window display with letterboxing/pillarboxing using
    sharp nearest-neighbor scaling to keep pixel-art graphics crisp and blur-free.

    Attributes:
        display_width (int): Current physical window width in pixels.
        display_height (int): Current physical window height in pixels.
    """

    # ==========================================================================
    # INITIALIZATION & DISPLAY CONFIGURATION
    # ==========================================================================

    def __init__(self, display_width: int = 1280, display_height: int = 720) -> None:
        """Initializes the viewport manager with the target window dimensions.

        Args:
            display_width: Initial display surface width in pixels. Defaults to 1280.
            display_height: Initial display surface height in pixels. Defaults to 720.
        """
        self.display_width = display_width
        self.display_height = display_height

    def update_display_size(self, width: int, height: int) -> None:
        """Updates stored display window dimensions after a resize or fullscreen toggle.

        Args:
            width: New physical window width in pixels.
            height: New physical window height in pixels.
        """
        self.display_width = width
        self.display_height = height

    # ==========================================================================
    # RENDERING & COORDINATE PROJECTION
    # ==========================================================================

    def render_to_screen(
        self,
        virtual_surface: pygame.Surface,
        target_surface: pygame.Surface,
    ) -> None:
        """Scales and centers a virtual surface onto the target display surface.

        Computes a uniform scale factor from ``virtual_surface.get_size()`` so
        the entire frame fits inside the display without distortion, fills any
        remaining margin with solid black letterbox/pillarbox bars, and blits
        the nearest-neighbor upscaled frame centered on ``target_surface``.

        Args:
            virtual_surface: Low-resolution offscreen canvas to present.
            target_surface: Active Pygame display surface (e.g., ``screen``).
        """
        vw, vh = virtual_surface.get_size()
        # Use the smaller axis ratio so the entire virtual canvas fits inside
        # the display without cropping or aspect-ratio stretching.
        scale = min(self.display_width / vw, self.display_height / vh)
        scaled_w = int(vw * scale)
        scaled_h = int(vh * scale)

        # Nearest-neighbor transform preserves crisp pixel edges (avoid smoothscale blur)
        scaled_surface = pygame.transform.scale(
            virtual_surface, (scaled_w, scaled_h)
        )

        # Center the scaled frame to create symmetrical pillarbox or letterbox bars
        dest_x = (self.display_width - scaled_w) // 2
        dest_y = (self.display_height - scaled_h) // 2

        target_surface.fill((0, 0, 0))
        target_surface.blit(scaled_surface, (dest_x, dest_y))

    def screen_to_virtual_pos(
        self, screen_pos: Tuple[int, int], virtual_surface: pygame.Surface
    ) -> Tuple[int, int]:
        """Translates high-resolution window cursor coordinates into virtual surface space.

        Inverts the uniform scale and centering offset applied by
        ``render_to_screen()`` so mouse clicks and hover checks align 1:1 with
        UI elements drawn on ``virtual_surface``.

        Args:
            screen_pos: Raw ``(x, y)`` mouse position in physical display pixels.
            virtual_surface: Active virtual canvas whose dimensions define the
                target coordinate space.

        Returns:
            Projected ``(vx, vy)`` integer coordinates in virtual surface space.
        """
        vw, vh = virtual_surface.get_size()
        scale = min(self.display_width / vw, self.display_height / vh)
        scaled_w = int(vw * scale)
        scaled_h = int(vh * scale)

        dest_x = (self.display_width - scaled_w) // 2
        dest_y = (self.display_height - scaled_h) // 2

        sx, sy = screen_pos
        # Subtract letterbox/pillarbox margin first before unscaling to 1:1 virtual pixels
        vx = int((sx - dest_x) / scale)
        vy = int((sy - dest_y) / scale)

        return (vx, vy)