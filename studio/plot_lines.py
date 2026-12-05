"""Antialiased plot strokes for Tk 8.6, using only the standard library."""
from itertools import groupby
import math
import struct
import tkinter as tk
import zlib


# Very dense or large views can exceed a live redraw budget. Tk's native
# lines provide a fast fallback with the same geometry and sample gaps.
MAX_PIXEL_STEPS = 24_000
MAX_IMAGE_PIXELS = 1_500_000


def clear(canvas):
    canvas.delete("all")
    canvas.plot_images = ()


def _pairs(points):
    return zip(points[::2], points[1::2])


def _segments(points, dash):
    """Keep a dash phase across each polyline, including around bends."""
    pairs = iter(_pairs(points))
    x0, y0 = next(pairs)
    phase = 0
    remaining = dash[0] if dash else 0
    for x1, y1 in pairs:
        if not dash:
            yield x0, y0, x1, y1
        else:
            dx, dy = x1 - x0, y1 - y0
            length = math.hypot(dx, dy)
            offset = 0
            while offset < length:
                next_offset = min(length, offset + remaining)
                if phase % 2 == 0:
                    yield (x0 + dx * offset / length, y0 + dy * offset / length,
                           x0 + dx * next_offset / length, y0 + dy * next_offset / length)
                remaining -= next_offset - offset
                offset = next_offset
                if remaining < 1e-6:
                    phase = (phase + 1) % len(dash)
                    remaining = dash[phase]
        x0, y0 = x1, y1


def _stroke(pixels, width, height, coords, stroke_width):
    """Cover pixels across the original line segment, in its dominant axis."""
    x0, y0, x1, y1 = coords
    steep = abs(y1 - y0) > abs(x1 - x0)
    if steep:
        x0, y0, x1, y1 = y0, x0, y1, x1
    if x1 < x0:
        x0, y0, x1, y1 = x1, y1, x0, y0
    slope = (y1 - y0) / (x1 - x0) if x1 != x0 else 0
    reach = stroke_width * math.hypot(1, slope) / 2 + .5
    pitch = width + 1  # PNG filter byte followed by coverage indices
    major_size, minor_size = (height, width) if steep else (width, height)
    major_stride, minor_stride = (pitch, 1) if steep else (1, pitch)
    for major in range(max(0, math.floor(x0 + .5)), min(major_size, math.floor(x1 + .5) + 1)):
        center = y0 + (major - x0) * slope
        offset = major * major_stride + 1
        low = max(0, math.ceil(center - reach))
        high = min(minor_size, math.floor(center + reach) + 1)
        for minor in range(low, high):
            coverage = min(255, int(255 * (reach - abs(minor - center)) + .5))
            pixel = offset + minor * minor_stride
            # Repeated samples and joins must not brighten the same stroke.
            if coverage > pixels[pixel]:
                pixels[pixel] = coverage


def _png(width, height, pixels, rgb):
    def chunk(kind, content):
        body = kind + content
        return struct.pack(">I", len(content)) + body + struct.pack(">I", zlib.crc32(body))

    # Each palette entry is the same stroke color at a different opacity.
    # Tk composites the palette in order over the grid and previous traces.
    header = struct.pack(">IIBBBBB", width, height, 8, 3, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"PLTE", rgb * 256) + chunk(b"tRNS", bytes(range(256)))
            + chunk(b"IDAT", zlib.compress(pixels, 1)) + chunk(b"IEND", b""))


class Strokes:
    """Batch a chart's sampled lines in transparent color layers."""
    def __init__(self, canvas):
        self.canvas = canvas
        self.paths = []
        self.arrows = []

    def line(self, points, color, width=2, dash=()):
        points = tuple(points)
        if len(points) >= 4:
            self.paths.append((points, color, width, dash))

    def ring(self, x, y, radius, color, width=1):
        steps = max(24, math.ceil(math.tau * radius / 4))
        points = []
        for i in range(steps + 1):
            angle = math.tau * i / steps
            points.extend((x + radius * math.cos(angle), y + radius * math.sin(angle)))
        self.line(points, color, width)

    def arrow(self, x0, y0, x1, y1, color, tags=()):
        if (x0, y0) != (x1, y1):
            self.arrows.append(((x0, y0, x1, y1), color, tags))

    def _native(self):
        for points, color, width, dash in self.paths:
            self.canvas.create_line(*points, fill=color, width=width, dash=dash)
        for points, color, tags in self.arrows:
            self.canvas.create_line(*points, fill=color, width=3, arrow="last", tags=tags)

    def paint(self):
        if not (self.paths or self.arrows):
            return
        if not isinstance(self.canvas, tk.Canvas):
            return self._native()
        paths = self.paths.copy()
        for (x0, y0, x1, y1), color, _ in self.arrows:
            dx, dy = x1 - x0, y1 - y0
            length = math.hypot(dx, dy)
            head = min(10, length * .65)
            ux, uy = dx / length, dy / length
            bx, by = x1 - ux * head, y1 - uy * head
            wing = head * .5
            paths.append(((x0, y0, x1, y1), color, 3, ()))
            paths.append(((bx + uy * wing, by - ux * wing, x1, y1,
                           bx - uy * wing, by + ux * wing), color, 2, ()))
        bounds = []
        steps = image_pixels = 0
        canvas_width, canvas_height = self.canvas.winfo_width(), self.canvas.winfo_height()
        for color, group in groupby(paths, key=lambda path: path[1]):
            group = list(group)
            xs, ys = [], []
            for points, _, _, _ in group:
                x, y = points[::2], points[1::2]
                xs.extend(x)
                ys.extend(y)
                steps += len(x) + sum(max(abs(b - a), abs(d - c))
                                      for a, b, c, d in zip(x, x[1:], y, y[1:]))
                if steps > MAX_PIXEL_STEPS:
                    return self._native()
            left = max(0, math.floor(min(xs)) - 4)
            top = max(0, math.floor(min(ys)) - 4)
            width = min(canvas_width, math.ceil(max(xs)) + 5) - left
            height = min(canvas_height, math.ceil(max(ys)) + 5) - top
            if width > 0 and height > 0:
                image_pixels += width * height
                if image_pixels > MAX_IMAGE_PIXELS:
                    return self._native()
                bounds.append((left, top, width, height, color, group))

        images = []
        try:
            for left, top, width, height, color, group in bounds:
                pixels = bytearray((width + 1) * height)
                for points, _, stroke_width, dash in group:
                    for x0, y0, x1, y1 in _segments(points, dash):
                        _stroke(pixels, width, height, (x0 - left, y0 - top, x1 - left, y1 - top), stroke_width)
                rgb = bytes(channel >> 8 for channel in self.canvas.winfo_rgb(color))
                photo = tk.PhotoImage(master=self.canvas, data=_png(width, height, pixels, rgb), format="png")
                images.append((left, top, photo))
        except tk.TclError:
            return self._native()
        for x, y, photo in images:
            self.canvas.create_image(x, y, image=photo, anchor="nw", tags="plot_strokes")
        self.canvas.plot_images = tuple(photo for _, _, photo in images)
