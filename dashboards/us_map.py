"""State outlines from the Census Bureau, flattened the way printed maps of the country are.

Alaska, Hawaii and Puerto Rico are drawn in the lower left and right, as usual. Alaska is drawn at
about a third of its size; every other state is to scale.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from itertools import pairwise
from math import cos, hypot, radians, sin, sqrt
from pathlib import Path

import shapefile

Point = tuple[float, float]
EARTH = 6371.0  # kilometers


def albers(center: Point, parallels: Point) -> Callable[[float, float], Point]:
    """An equal-area projection, so a state's size on the map is its real size. In kilometers."""
    low, high = (radians(p) for p in parallels)
    n = (sin(low) + sin(high)) / 2
    c = cos(low) ** 2 + 2 * n * sin(low)
    middle = sqrt(c - 2 * n * sin(radians(center[1]))) / n

    def project(longitude: float, latitude: float) -> Point:
        if longitude > 0:  # the Aleutian Islands cross the date line
            longitude -= 360
        distance = sqrt(c - 2 * n * sin(radians(latitude))) / n
        angle = n * radians(longitude - center[0])
        return EARTH * distance * sin(angle), EARTH * (middle - distance * cos(angle))

    return project


MAINLAND = albers((-96.6, 38.7), (29.5, 45.5))
# code -> projection, scale, and where its center goes on the mainland's map
INSETS: dict[str, tuple[Callable[[float, float], Point], float, Point]] = {
    "AK": (albers((-154, 60), (55, 65)), 0.35, (-1730, -1200)),
    "HI": (albers((-157, 20.6), (8, 18)), 1.0, (-960, -1430)),
    "PR": (albers((-66.4, 18.2), (8, 18)), 1.0, (2050, -1400)),
}


@dataclass
class Outline:
    code: str
    pieces: list[list[Point]]  # largest first
    label: Point  # the roomiest spot in the largest piece
    room: float  # kilometers from that spot to the nearest border


def outlines(source: Path) -> Iterator[Outline]:
    with shapefile.Reader(str(source)) as reader:
        for item in reader.iterShapeRecords():
            code = item.record["STUSPS"]
            project, scale, (left, up) = INSETS.get(code, (MAINLAND, 1.0, (0, 0)))
            flat = [(x * scale + left, y * scale + up) for x, y in
                    (project(*point[:2]) for point in item.shape.points)]  # fmt: skip
            starts = [*item.shape.parts, len(flat)]
            pieces = [flat[a:b] for a, b in pairwise(starts)]
            # The Census Bureau draws land clockwise and holes the other way.
            if any(area(p) > 0 for p in pieces):
                raise ValueError(f"{code} has a hole, which this map cannot draw")
            pieces.sort(key=area)
            yield Outline(code, pieces, *roomiest(pieces[0]))


def area(ring: list[Point]) -> float:
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in pairwise(ring)) / 2


def roomiest(ring: list[Point], steps: int = 30) -> tuple[Point, float]:
    """Where a name fits best: the point inside the outline that is farthest from its border."""
    thin = ring[:: max(1, len(ring) // 150)]
    edges = list(zip(thin, thin[1:] + thin[:1], strict=True))
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    wide, tall = max(xs) - min(xs), max(ys) - min(ys)
    best, room = ring[0], 0.0
    for i in range(1, steps):
        for j in range(1, steps):
            point = (min(xs) + wide * i / steps, min(ys) + tall * j / steps)
            if not inside(point, edges):
                continue
            gap = min(to_edge(point, *edge) for edge in edges)
            if gap > room:
                best, room = point, gap
    return best, room


def inside(point: Point, edges: list[tuple[Point, Point]]) -> bool:
    x, y = point
    crossings = sum(
        (a[1] > y) != (b[1] > y) and x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]
        for a, b in edges
    )
    return crossings % 2 == 1


def to_edge(point: Point, a: Point, b: Point) -> float:
    along_x, along_y = b[0] - a[0], b[1] - a[1]
    length = along_x**2 + along_y**2
    share = 0.0
    if length:
        share = ((point[0] - a[0]) * along_x + (point[1] - a[1]) * along_y) / length
    share = min(1.0, max(0.0, share))
    return hypot(point[0] - a[0] - share * along_x, point[1] - a[1] - share * along_y)
