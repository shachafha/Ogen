from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from app.domain.floor.models import CorridorExtractionResult
from app.domain.floor.room_extraction import OpenCvRoomExtractor


@dataclass(frozen=True)
class AdaptivePreprocessProfile:
    dark_ratio: float
    interior_free_ratio: float
    wall_component_density: float
    cleanup_scale: float


class CorridorExtractor(Protocol):
    def extract(
        self,
        *,
        image_path: Path,
        floor_id: str | None = None,
        output_dir: Path | None = None,
    ) -> CorridorExtractionResult:
        ...


@dataclass(frozen=True)
class CorridorExtractionConfig:
    wall_dilation_px: int = 5
    wall_gap_closing_px: int = 5
    doorway_suppression_px: int = 9
    interior_envelope_closing_px: int = 25
    interior_min_component_area_ratio: float = 0.02
    raw_text_remove_max_area_ratio: float = 0.00006
    raw_text_remove_max_span_ratio: float = 0.012
    raw_text_remove_max_aspect_ratio: float = 1.8
    interior_hole_fill_area_ratio: float = 0.0012
    text_interior_margin_px: int = 2
    free_space_text_island_max_area_ratio: float = 0.0025
    free_space_text_island_max_span_ratio: float = 0.06
    corridor_min_width_ratio: float = 0.018
    corridor_max_width_ratio: float = 0.075
    corridor_reconstruction_width_ratio: float = 0.095
    corridor_core_max_width_ratio: float = 0.05
    corridor_min_run_ratio: float = 0.05
    corridor_aspect_ratio: float = 1.45
    centerline_balance_ratio: float = 0.06
    min_corridor_component_area_ratio: float = 0.0008
    branch_prune_length_ratio: float = 0.022
    narrow_neck_opening_px: int = 13
    backbone_seed_dilation_px: int = 3
    final_reconstruction_steps_ratio: float = 0.035
    final_reconstruction_min_width_ratio: float = 0.012
    blob_killer_min_area_ratio: float = 0.01
    blob_killer_max_aspect_ratio: float = 2.4
    blob_killer_max_fill_ratio: float = 0.78
    blob_killer_min_backbone_support_ratio: float = 0.012
    blob_killer_min_skeleton_density: float = 0.06
    backbone_distance_limit_ratio: float = 0.028
    corridor_score_min_backbone_ratio: float = 0.016
    corridor_score_min_length_area_ratio: float = 0.03
    corridor_score_min_aspect_ratio: float = 2.2
    corridor_score_large_area_ratio: float = 0.006
    debug_artifacts: bool = False


class OpenCvCorridorExtractor:
    """Extract corridor masks from floorplans using classical CV heuristics."""

    def __init__(
        self,
        config: CorridorExtractionConfig | None = None,
        room_extractor: OpenCvRoomExtractor | None = None,
    ):
        self.config = config or CorridorExtractionConfig()
        self.room_extractor = room_extractor or OpenCvRoomExtractor()

    def extract(
        self,
        *,
        image_path: Path,
        floor_id: str | None = None,
        output_dir: Path | None = None,
    ) -> CorridorExtractionResult:
        cv2, np = self.room_extractor._load_cv2()
        gray = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
        if gray is None:
            raise ValueError(f"Could not read floorplan image: {image_path}")

        source_id = floor_id or image_path.stem
        pipeline = self._run_pipeline(cv2=cv2, np=np, gray=gray)
        height, width = gray.shape[:2]

        artifact_paths: dict[str, str] = {}
        if output_dir is not None:
            artifact_paths = self._write_artifacts(
                cv2=cv2,
                gray=gray,
                output_dir=output_dir,
                stages=pipeline["stages"],
                metrics=pipeline["metrics"],
                warnings=pipeline["warnings"],
                source_id=source_id,
            )

        return CorridorExtractionResult(
            source_id=source_id,
            image_width=width,
            image_height=height,
            artifact_paths=artifact_paths,
            warnings=tuple(pipeline["warnings"]),
            metrics=pipeline["metrics"],
        )

    def _run_pipeline(self, *, cv2, np, gray):
        height, width = gray.shape[:2]
        warnings: list[str] = []
        stages: dict[str, Any] = {}

        dark = self.room_extractor._dark_line_mask(cv2, np, gray)
        dark = self.room_extractor._remove_technical_guides(cv2, np, gray, dark)
        adaptive_profile = self._build_adaptive_profile(cv2=cv2, np=np, dark=dark, width=width, height=height)
        dark = self._remove_text_components(
            cv2=cv2,
            np=np,
            dark=dark,
            width=width,
            height=height,
            profile=adaptive_profile,
        )
        stages["text_cleaned_dark_mask"] = dark
        wall_mask = self.room_extractor._build_wall_mask(cv2, np, dark)
        wall_mask = self.room_extractor._filter_wall_components(cv2, np, wall_mask)
        stages["wall_mask"] = wall_mask

        interior_mask = self._isolate_building_interior(cv2=cv2, np=np, wall_mask=wall_mask)
        stages["interior_mask"] = interior_mask

        leak_suppressed_wall_mask = self._suppress_wall_gaps(
            cv2=cv2,
            wall_mask=wall_mask,
            profile=adaptive_profile,
        )
        stages["wall_gap_suppressed_mask"] = leak_suppressed_wall_mask

        free_space = cv2.bitwise_not(leak_suppressed_wall_mask)
        interior_free_space = cv2.bitwise_and(free_space, interior_mask)
        interior_free_space = self._fill_small_holes(
            cv2=cv2,
            np=np,
            mask=interior_free_space,
            width=width,
            height=height,
            profile=adaptive_profile,
        )
        interior_free_space = self._fill_free_space_text_islands(
            cv2=cv2,
            np=np,
            mask=interior_free_space,
            width=width,
            height=height,
            profile=adaptive_profile,
        )
        stages["free_space_text_islands_removed"] = interior_free_space.copy()
        stages["free_space_mask"] = interior_free_space

        if cv2.countNonZero(interior_free_space) == 0:
            warnings.append("No interior free space remained after building-envelope isolation.")
            return {
                "warnings": warnings,
                "metrics": {
                    "interior_free_pixels": 0,
                    "corridor_mask_pixels": 0,
                },
                "stages": self._empty_stages(np=np, like=gray, stages=stages),
            }

        distance_map = cv2.distanceTransform(interior_free_space, cv2.DIST_L2, 3)
        width_band_mask = self._build_width_band_mask(
            cv2=cv2,
            np=np,
            interior_free_space=interior_free_space,
            distance_map=distance_map,
            width=width,
            height=height,
        )
        stages["distance_band_mask"] = width_band_mask

        skeleton = self._skeletonize(cv2=cv2, np=np, binary_mask=width_band_mask)
        stages["skeleton"] = skeleton

        backbone_mask = self._prune_skeleton(
            cv2=cv2,
            np=np,
            skeleton=skeleton,
            distance_map=distance_map,
            width=width,
            height=height,
        )
        stages["backbone_mask"] = backbone_mask

        corridor_core_mask = self._build_corridor_core(
            cv2=cv2,
            np=np,
            backbone_mask=backbone_mask,
            width_band_mask=width_band_mask,
            distance_map=distance_map,
            width=width,
            height=height,
        )
        stages["corridor_core_mask"] = corridor_core_mask

        room_pruned_mask = self._prune_room_mouths(
            cv2=cv2,
            np=np,
            width_band_mask=width_band_mask,
            backbone_mask=backbone_mask,
            width=width,
            height=height,
        )
        room_pruned_mask = self._remove_compact_room_blobs(
            cv2=cv2,
            np=np,
            mask=room_pruned_mask,
            backbone_mask=backbone_mask,
            width=width,
            height=height,
        )
        stages["room_pruned_mask"] = room_pruned_mask

        scored_corridor_mask = self._filter_regions_by_corridor_score(
            cv2=cv2,
            np=np,
            mask=room_pruned_mask,
            corridor_core_mask=corridor_core_mask,
            backbone_mask=backbone_mask,
            width=width,
            height=height,
        )
        stages["scored_corridor_mask"] = scored_corridor_mask

        corridor_mask = self._reconstruct_corridor_mask(
            cv2=cv2,
            np=np,
            scored_corridor_mask=scored_corridor_mask,
            corridor_core_mask=corridor_core_mask,
            backbone_mask=backbone_mask,
            interior_free_space=interior_free_space,
            distance_map=distance_map,
            width=width,
            height=height,
        )
        stages["corridor_mask"] = corridor_mask

        if cv2.countNonZero(corridor_mask) == 0:
            warnings.append("No corridor mask pixels survived the extraction pipeline.")

        metrics = {
            "dark_ratio": round(adaptive_profile.dark_ratio, 6),
            "interior_free_ratio": round(adaptive_profile.interior_free_ratio, 6),
            "wall_component_density": round(adaptive_profile.wall_component_density, 8),
            "cleanup_scale": adaptive_profile.cleanup_scale,
            "interior_free_pixels": int(cv2.countNonZero(interior_free_space)),
            "width_band_pixels": int(cv2.countNonZero(width_band_mask)),
            "backbone_pixels": int(cv2.countNonZero(backbone_mask)),
            "corridor_mask_pixels": int(cv2.countNonZero(corridor_mask)),
            "interior_coverage_ratio": round(
                float(cv2.countNonZero(corridor_mask)) / max(float(cv2.countNonZero(interior_free_space)), 1.0),
                6,
            ),
        }

        return {"warnings": warnings, "metrics": metrics, "stages": stages}

    def _empty_stages(self, *, np, like, stages: dict[str, Any]):
        blank = np.zeros_like(like, dtype=np.uint8)
        for key in (
            "distance_band_mask",
            "skeleton",
            "backbone_mask",
            "corridor_core_mask",
            "room_pruned_mask",
            "scored_corridor_mask",
            "corridor_mask",
        ):
            stages.setdefault(key, blank.copy())
        return stages

    def _build_adaptive_profile(self, *, cv2, np, dark, width: int, height: int) -> AdaptivePreprocessProfile:
        image_area = max(float(width * height), 1.0)
        dark_ratio = float(cv2.countNonZero(dark)) / image_area

        provisional_wall_mask = self.room_extractor._build_wall_mask(cv2, np, dark)
        provisional_wall_mask = self.room_extractor._filter_wall_components(cv2, np, provisional_wall_mask)
        component_count, _, _, _ = cv2.connectedComponentsWithStats(provisional_wall_mask, connectivity=8)
        wall_component_density = float(max(component_count - 1, 0)) / image_area

        provisional_free_space = cv2.bitwise_not(provisional_wall_mask)
        provisional_interior = self.room_extractor._remove_border_connected_space(cv2, np, provisional_free_space)
        interior_free_ratio = float(cv2.countNonZero(provisional_interior)) / image_area

        if dark_ratio > 0.22:
            cleanup_scale = 0.45
        elif dark_ratio > 0.16:
            cleanup_scale = 0.55
        elif interior_free_ratio < 0.06:
            cleanup_scale = 0.3
        elif interior_free_ratio < 0.12:
            cleanup_scale = 0.45
        elif interior_free_ratio < 0.2:
            cleanup_scale = 0.6
        elif wall_component_density > 0.00018:
            cleanup_scale = 0.65
        elif wall_component_density > 0.00008:
            cleanup_scale = 0.8
        else:
            cleanup_scale = 1.0
        return AdaptivePreprocessProfile(
            dark_ratio=dark_ratio,
            interior_free_ratio=interior_free_ratio,
            wall_component_density=wall_component_density,
            cleanup_scale=cleanup_scale,
        )

    def _isolate_building_interior(self, *, cv2, np, wall_mask):
        height, width = wall_mask.shape[:2]
        kernel_size = max(7, self.config.interior_envelope_closing_px)
        if kernel_size % 2 == 0:
            kernel_size += 1
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel_size, kernel_size))
        envelope_walls = cv2.morphologyEx(wall_mask, cv2.MORPH_CLOSE, kernel, iterations=1)
        envelope_walls = cv2.dilate(envelope_walls, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)), iterations=1)
        free_inside = cv2.bitwise_not(envelope_walls)
        interior = self.room_extractor._remove_border_connected_space(cv2, np, free_inside)

        count, labels, stats, _ = cv2.connectedComponentsWithStats(interior, connectivity=8)
        min_area = float(height * width) * self.config.interior_min_component_area_ratio
        kept = np.zeros_like(interior)
        for idx in range(1, count):
            area = float(stats[idx, cv2.CC_STAT_AREA])
            if area >= min_area:
                kept[labels == idx] = 255
        if cv2.countNonZero(kept) == 0:
            return interior
        return kept

    def _suppress_wall_gaps(self, *, cv2, wall_mask, profile: AdaptivePreprocessProfile):
        closed = wall_mask.copy()
        gap_kernel_size = max(3, round(self.config.wall_gap_closing_px * profile.cleanup_scale))
        gap_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (gap_kernel_size, gap_kernel_size))
        closed = cv2.morphologyEx(closed, cv2.MORPH_CLOSE, gap_kernel, iterations=1)

        doorway_kernel_size = max(gap_kernel_size, round(self.config.doorway_suppression_px * profile.cleanup_scale))
        if doorway_kernel_size % 2 == 0:
            doorway_kernel_size += 1
        doorway_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (doorway_kernel_size, doorway_kernel_size))
        closed = cv2.morphologyEx(closed, cv2.MORPH_CLOSE, doorway_kernel, iterations=1)

        dilate_kernel_size = max(1, self.config.wall_dilation_px)
        dilate_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (dilate_kernel_size, dilate_kernel_size))
        return cv2.dilate(closed, dilate_kernel, iterations=1)

    def _remove_text_components(self, *, cv2, np, dark, width: int, height: int, profile: AdaptivePreprocessProfile):
        count, labels, stats, _ = cv2.connectedComponentsWithStats(dark, connectivity=8)
        cleaned = dark.copy()
        max_area = float(width * height) * self.config.raw_text_remove_max_area_ratio * profile.cleanup_scale
        max_span = float(min(width, height)) * self.config.raw_text_remove_max_span_ratio * profile.cleanup_scale

        for idx in range(1, count):
            area = float(stats[idx, cv2.CC_STAT_AREA])
            component_width = float(stats[idx, cv2.CC_STAT_WIDTH])
            component_height = float(stats[idx, cv2.CC_STAT_HEIGHT])
            if component_width <= 0 or component_height <= 0:
                continue

            aspect_ratio = max(component_width, component_height) / max(min(component_width, component_height), 1.0)
            is_tiny_compact = (
                area <= max_area
                and component_width <= max_span
                and component_height <= max_span
                and aspect_ratio <= self.config.raw_text_remove_max_aspect_ratio
            )

            if is_tiny_compact:
                cleaned[labels == idx] = 0

        return cleaned

    def _fill_small_holes(self, *, cv2, np, mask, width: int, height: int, profile: AdaptivePreprocessProfile):
        inverted = cv2.bitwise_not(mask)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(inverted, connectivity=8)
        filled = mask.copy()
        max_hole_area = float(width * height) * self.config.interior_hole_fill_area_ratio * profile.cleanup_scale

        for idx in range(1, count):
            x = int(stats[idx, cv2.CC_STAT_LEFT])
            y = int(stats[idx, cv2.CC_STAT_TOP])
            w = int(stats[idx, cv2.CC_STAT_WIDTH])
            h = int(stats[idx, cv2.CC_STAT_HEIGHT])
            area = float(stats[idx, cv2.CC_STAT_AREA])
            touches_border = x == 0 or y == 0 or (x + w) >= width or (y + h) >= height
            if not touches_border and area <= max_hole_area:
                filled[labels == idx] = 255

        return filled

    def _fill_free_space_text_islands(self, *, cv2, np, mask, width: int, height: int, profile: AdaptivePreprocessProfile):
        inverted = cv2.bitwise_not(mask)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(inverted, connectivity=8)
        filled = mask.copy()
        max_area = float(width * height) * self.config.free_space_text_island_max_area_ratio * profile.cleanup_scale
        max_span = float(min(width, height)) * self.config.free_space_text_island_max_span_ratio * profile.cleanup_scale

        for idx in range(1, count):
            x = int(stats[idx, cv2.CC_STAT_LEFT])
            y = int(stats[idx, cv2.CC_STAT_TOP])
            w = int(stats[idx, cv2.CC_STAT_WIDTH])
            h = int(stats[idx, cv2.CC_STAT_HEIGHT])
            area = float(stats[idx, cv2.CC_STAT_AREA])
            touches_border = x == 0 or y == 0 or (x + w) >= width or (y + h) >= height
            if touches_border:
                continue

            component = labels == idx
            aspect_ratio = max(w, h) / max(min(w, h), 1)
            is_text_like_island = (
                area <= max_area
                and w <= max_span
                and h <= max_span
                and aspect_ratio <= 6.0
            )
            if is_text_like_island:
                filled[component] = 255

        return filled

    def _build_width_band_mask(
        self,
        *,
        cv2,
        np,
        interior_free_space,
        distance_map,
        width: int,
        height: int,
    ):
        binary = (interior_free_space > 0).astype(np.uint8)
        if not np.any(binary):
            return np.zeros_like(interior_free_space)

        base_size = min(width, height)
        min_width = max(6, round(base_size * self.config.corridor_min_width_ratio))
        max_width = max(min_width + 4, round(base_size * self.config.corridor_max_width_ratio))
        min_run = max(max_width + 8, round(base_size * self.config.corridor_min_run_ratio))
        balance_tolerance = max(3, round(base_size * self.config.centerline_balance_ratio))
        local_width = distance_map * 2.0

        left, right, up, down = self._axis_run_lengths(np=np, binary=binary)
        horizontal_span = left + right - 1
        vertical_span = up + down - 1

        width_band = (local_width >= min_width) & (local_width <= max_width)
        horizontal_support = (
            width_band
            & (horizontal_span >= min_run)
            & (horizontal_span >= np.maximum(vertical_span, 1) * self.config.corridor_aspect_ratio)
            & (np.abs(up - down) <= balance_tolerance * 2)
        )
        vertical_support = (
            width_band
            & (vertical_span >= min_run)
            & (vertical_span >= np.maximum(horizontal_span, 1) * self.config.corridor_aspect_ratio)
            & (np.abs(left - right) <= balance_tolerance * 2)
        )
        junction_support = (
            width_band
            & (horizontal_span >= min_run * 0.45)
            & (vertical_span >= min_run * 0.45)
            & (np.abs(left - right) <= balance_tolerance * 2)
            & (np.abs(up - down) <= balance_tolerance * 2)
        )

        mask = np.zeros_like(interior_free_space)
        mask[horizontal_support | vertical_support | junction_support] = 255
        close_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
        open_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, close_kernel, iterations=1)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, open_kernel, iterations=1)
        return self._filter_corridor_components(cv2=cv2, np=np, corridor_mask=mask)

    def _axis_run_lengths(self, *, np, binary):
        height, width = binary.shape
        left = np.zeros((height, width), dtype=np.int32)
        right = np.zeros((height, width), dtype=np.int32)
        up = np.zeros((height, width), dtype=np.int32)
        down = np.zeros((height, width), dtype=np.int32)

        for y in range(height):
            run = 0
            for x in range(width):
                run = run + 1 if binary[y, x] else 0
                left[y, x] = run
            run = 0
            for x in range(width - 1, -1, -1):
                run = run + 1 if binary[y, x] else 0
                right[y, x] = run

        for x in range(width):
            run = 0
            for y in range(height):
                run = run + 1 if binary[y, x] else 0
                up[y, x] = run
            run = 0
            for y in range(height - 1, -1, -1):
                run = run + 1 if binary[y, x] else 0
                down[y, x] = run

        return left, right, up, down

    def _filter_corridor_components(self, *, cv2, np, corridor_mask):
        count, labels, stats, _ = cv2.connectedComponentsWithStats(corridor_mask, connectivity=8)
        min_area = corridor_mask.shape[0] * corridor_mask.shape[1] * self.config.min_corridor_component_area_ratio
        filtered = np.zeros_like(corridor_mask)
        for idx in range(1, count):
            area = float(stats[idx, cv2.CC_STAT_AREA])
            if area >= min_area:
                filtered[labels == idx] = 255
        return filtered

    def _skeletonize(self, *, cv2, np, binary_mask):
        working = binary_mask.copy()
        skeleton = np.zeros_like(working)
        element = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
        while cv2.countNonZero(working) > 0:
            opened = cv2.morphologyEx(working, cv2.MORPH_OPEN, element)
            residue = cv2.subtract(working, opened)
            skeleton = cv2.bitwise_or(skeleton, residue)
            working = cv2.erode(working, element)
        return skeleton

    def _prune_skeleton(self, *, cv2, np, skeleton, distance_map, width: int, height: int):
        points = {tuple(point) for point in np.argwhere(skeleton > 0)}
        if not points:
            return np.zeros_like(skeleton)

        min_branch_length = max(8, round(min(width, height) * self.config.branch_prune_length_ratio))
        neighbor_cache: dict[tuple[int, int], list[tuple[int, int]]] = {}

        def neighbors(point: tuple[int, int]) -> list[tuple[int, int]]:
            if point in neighbor_cache:
                return neighbor_cache[point]
            y, x = point
            items = [
                (ny, nx)
                for ny in range(y - 1, y + 2)
                for nx in range(x - 1, x + 2)
                if (ny, nx) != point and (ny, nx) in points
            ]
            neighbor_cache[point] = items
            return items

        degrees = {point: len(neighbors(point)) for point in points}
        junctions = {point for point, degree in degrees.items() if degree >= 3}
        endpoints = [point for point, degree in degrees.items() if degree <= 1]
        remove: set[tuple[int, int]] = set()
        visited_paths: set[tuple[int, int]] = set()

        for endpoint in endpoints:
            if endpoint not in points or endpoint in visited_paths:
                continue
            path = [endpoint]
            prev = None
            current = endpoint
            while True:
                visited_paths.add(current)
                next_points = [item for item in neighbors(current) if item != prev and item not in remove]
                if not next_points:
                    break
                if len(next_points) > 1:
                    break
                nxt = next_points[0]
                path.append(nxt)
                if nxt in junctions or degrees.get(nxt, 0) <= 1:
                    visited_paths.add(nxt)
                    break
                prev, current = current, nxt

            removable_path = [point for point in path if point not in junctions]
            average_width = sum(float(distance_map[y, x]) * 2.0 for y, x in removable_path or path) / max(
                len(removable_path or path), 1
            )
            if len(removable_path) < min_branch_length and average_width <= max(4.0, min_branch_length * 0.6):
                remove.update(removable_path)

        pruned = np.zeros_like(skeleton)
        for y, x in points:
            if (y, x) not in remove:
                pruned[y, x] = 255

        count, labels, stats, _ = cv2.connectedComponentsWithStats(pruned, connectivity=8)
        min_component_area = max(3, min_branch_length // 2)
        filtered = np.zeros_like(pruned)
        for idx in range(1, count):
            if int(stats[idx, cv2.CC_STAT_AREA]) >= min_component_area:
                filtered[labels == idx] = 255
        return filtered

    def _prune_room_mouths(self, *, cv2, np, width_band_mask, backbone_mask, width: int, height: int):
        if cv2.countNonZero(width_band_mask) == 0 or cv2.countNonZero(backbone_mask) == 0:
            return np.zeros_like(width_band_mask)

        opening_size = max(3, self.config.narrow_neck_opening_px)
        if opening_size % 2 == 0:
            opening_size += 1
        opening_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (opening_size, opening_size))
        opened = cv2.morphologyEx(width_band_mask, cv2.MORPH_OPEN, opening_kernel, iterations=1)

        seed_radius = max(1, self.config.backbone_seed_dilation_px)
        seed_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (seed_radius * 2 + 1, seed_radius * 2 + 1))
        backbone_seed = cv2.dilate(backbone_mask, seed_kernel, iterations=1)
        seed_mask = cv2.bitwise_and(opened, backbone_seed)
        if cv2.countNonZero(seed_mask) == 0:
            seed_mask = cv2.bitwise_and(width_band_mask, backbone_seed)

        steps = max(2, round(min(width, height) * 0.012))
        reconstructed = self._masked_dilate(cv2=cv2, seed=seed_mask, mask=width_band_mask, steps=steps)
        return self._filter_components_touching_seed(
            cv2=cv2,
            np=np,
            mask=reconstructed,
            seed=backbone_seed,
        )

    def _build_corridor_core(
        self,
        *,
        cv2,
        np,
        backbone_mask,
        width_band_mask,
        distance_map,
        width: int,
        height: int,
    ):
        if cv2.countNonZero(backbone_mask) == 0 or cv2.countNonZero(width_band_mask) == 0:
            return np.zeros_like(backbone_mask)

        base_size = min(width, height)
        min_width = max(4, round(base_size * self.config.final_reconstruction_min_width_ratio))
        core_max_width = max(min_width + 2, round(base_size * self.config.corridor_core_max_width_ratio))
        local_width = distance_map * 2.0

        strict_band = np.zeros_like(width_band_mask)
        strict_band[
            (width_band_mask > 0)
            & (local_width >= min_width)
            & (local_width <= core_max_width)
        ] = 255
        if cv2.countNonZero(strict_band) == 0:
            return cv2.bitwise_and(backbone_mask, width_band_mask)

        seed_kernel = cv2.getStructuringElement(
            cv2.MORPH_ELLIPSE,
            (self.config.backbone_seed_dilation_px * 2 + 1, self.config.backbone_seed_dilation_px * 2 + 1),
        )
        seed = cv2.dilate(backbone_mask, seed_kernel, iterations=1)
        seed = cv2.bitwise_and(seed, strict_band)
        if cv2.countNonZero(seed) == 0:
            seed = cv2.bitwise_and(backbone_mask, strict_band)
        return self._masked_dilate(
            cv2=cv2,
            seed=seed,
            mask=strict_band,
            steps=max(1, round(base_size * 0.008)),
        )

    def _filter_regions_by_corridor_score(
        self,
        *,
        cv2,
        np,
        mask,
        corridor_core_mask,
        backbone_mask,
        width: int,
        height: int,
    ):
        if cv2.countNonZero(mask) == 0:
            return mask

        count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        filtered = np.zeros_like(mask)
        image_area = float(width * height)

        for idx in range(1, count):
            component = labels == idx
            area = float(stats[idx, cv2.CC_STAT_AREA])
            bbox_w = float(stats[idx, cv2.CC_STAT_WIDTH])
            bbox_h = float(stats[idx, cv2.CC_STAT_HEIGHT])
            if bbox_w <= 0 or bbox_h <= 0:
                continue

            aspect_ratio = max(bbox_w, bbox_h) / max(min(bbox_w, bbox_h), 1.0)
            backbone_area = float(np.count_nonzero(backbone_mask[component]))
            core_area = float(np.count_nonzero(corridor_core_mask[component]))
            backbone_ratio = backbone_area / max(area, 1.0)
            length_area_ratio = (backbone_area + core_area) / max(area, 1.0)

            keep = (
                area < image_area * self.config.corridor_score_large_area_ratio
                or (
                    backbone_ratio >= self.config.corridor_score_min_backbone_ratio
                    and (
                        aspect_ratio >= self.config.corridor_score_min_aspect_ratio
                        or length_area_ratio >= self.config.corridor_score_min_length_area_ratio
                    )
                )
            )

            if keep:
                filtered[component] = 255

        return filtered

    def _reconstruct_corridor_mask(
        self,
        *,
        cv2,
        np,
        scored_corridor_mask,
        corridor_core_mask,
        backbone_mask,
        interior_free_space,
        distance_map,
        width: int,
        height: int,
    ):
        if cv2.countNonZero(scored_corridor_mask) == 0 or cv2.countNonZero(backbone_mask) == 0:
            return np.zeros_like(scored_corridor_mask)

        base_size = min(width, height)
        max_width = max(8, round(base_size * self.config.corridor_reconstruction_width_ratio))
        min_width = max(4, round(base_size * self.config.final_reconstruction_min_width_ratio))
        steps = max(2, round(base_size * self.config.final_reconstruction_steps_ratio))
        local_width = distance_map * 2.0
        regrow_band = np.zeros_like(scored_corridor_mask)
        regrow_band[
            (scored_corridor_mask > 0)
            & (local_width >= min_width)
            & (local_width <= max_width)
        ] = 255
        seed = cv2.bitwise_or(corridor_core_mask, cv2.bitwise_and(backbone_mask, regrow_band))
        seed = cv2.bitwise_and(seed, regrow_band)
        expanded = self._masked_dilate(cv2=cv2, seed=seed, mask=regrow_band, steps=steps)
        constrained = np.zeros_like(expanded)
        constrained[
            (expanded > 0)
            & (local_width >= min_width)
            & (local_width <= max_width)
        ] = 255

        seed_radius = max(1, self.config.backbone_seed_dilation_px)
        seed_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (seed_radius * 2 + 1, seed_radius * 2 + 1))
        backbone_seed = cv2.dilate(backbone_mask, seed_kernel, iterations=1)
        constrained = self._filter_components_touching_seed(
            cv2=cv2,
            np=np,
            mask=constrained,
            seed=backbone_seed,
        )
        constrained = self._limit_distance_from_backbone(
            cv2=cv2,
            np=np,
            mask=constrained,
            backbone_mask=backbone_mask,
            width=width,
            height=height,
        )
        constrained = self._remove_compact_room_blobs(
            cv2=cv2,
            np=np,
            mask=constrained,
            backbone_mask=backbone_mask,
            width=width,
            height=height,
        )
        close_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        return cv2.morphologyEx(constrained, cv2.MORPH_CLOSE, close_kernel, iterations=1)

    def _masked_dilate(self, *, cv2, seed, mask, steps: int):
        current = seed.copy()
        kernel = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
        for _ in range(max(0, steps)):
            current = cv2.dilate(current, kernel, iterations=1)
            current = cv2.bitwise_and(current, mask)
        return current

    def _filter_components_touching_seed(self, *, cv2, np, mask, seed):
        count, labels, _, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        filtered = np.zeros_like(mask)
        for idx in range(1, count):
            component = labels == idx
            if np.any(seed[component] > 0):
                filtered[component] = 255
        return filtered

    def _remove_compact_room_blobs(self, *, cv2, np, mask, backbone_mask, width: int, height: int):
        if cv2.countNonZero(mask) == 0:
            return mask

        count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        filtered = np.zeros_like(mask)
        image_area = float(width * height)

        for idx in range(1, count):
            area = float(stats[idx, cv2.CC_STAT_AREA])
            component_width = float(stats[idx, cv2.CC_STAT_WIDTH])
            component_height = float(stats[idx, cv2.CC_STAT_HEIGHT])
            if component_width <= 0 or component_height <= 0:
                continue

            aspect_ratio = max(component_width, component_height) / max(min(component_width, component_height), 1.0)
            fill_ratio = area / max(component_width * component_height, 1.0)
            component = labels == idx
            backbone_support = float(np.count_nonzero(backbone_mask[component])) / max(area, 1.0)
            skeleton_density = backbone_support * max(aspect_ratio, 1.0)

            looks_like_room_blob = (
                area >= image_area * self.config.blob_killer_min_area_ratio
                and fill_ratio >= self.config.blob_killer_max_fill_ratio
                and (
                    aspect_ratio <= self.config.blob_killer_max_aspect_ratio
                    or skeleton_density <= self.config.blob_killer_min_skeleton_density
                )
                and backbone_support <= self.config.blob_killer_min_backbone_support_ratio * max(1.0, aspect_ratio * 0.6)
            )

            if not looks_like_room_blob:
                filtered[component] = 255

        return filtered

    def _limit_distance_from_backbone(self, *, cv2, np, mask, backbone_mask, width: int, height: int):
        if cv2.countNonZero(mask) == 0 or cv2.countNonZero(backbone_mask) == 0:
            return np.zeros_like(mask)

        inverted_backbone = cv2.bitwise_not(backbone_mask)
        distance_to_backbone = cv2.distanceTransform(inverted_backbone, cv2.DIST_L2, 3)
        max_distance = max(10.0, min(width, height) * self.config.backbone_distance_limit_ratio)
        limited = np.zeros_like(mask)
        limited[(mask > 0) & (distance_to_backbone <= max_distance)] = 255

        # Reconnect only regions still genuinely explained by the backbone.
        seed_kernel = cv2.getStructuringElement(
            cv2.MORPH_ELLIPSE,
            (self.config.backbone_seed_dilation_px * 2 + 1, self.config.backbone_seed_dilation_px * 2 + 1),
        )
        seed = cv2.dilate(backbone_mask, seed_kernel, iterations=1)
        return self._filter_components_touching_seed(cv2=cv2, np=np, mask=limited, seed=seed)


    def _write_artifacts(
        self,
        *,
        cv2,
        gray,
        output_dir: Path,
        stages: dict[str, Any],
        metrics: dict[str, Any],
        warnings: list[str],
        source_id: str,
    ) -> dict[str, str]:
        output_dir.mkdir(parents=True, exist_ok=True)
        artifact_paths: dict[str, str] = {}

        required = {
            "corridor_mask": "corridor_mask.png",
            "corridor_overlay": "corridor_overlay.png",
            "corridor_debug": "corridor_debug.json",
        }
        optional = {
            "text_cleaned_dark_mask": "text_cleaned_dark_mask.png",
            "wall_mask": "wall_mask.png",
            "interior_mask": "interior_mask.png",
            "wall_gap_suppressed_mask": "wall_gap_suppressed_mask.png",
            "free_space_text_islands_removed": "free_space_text_islands_removed.png",
            "free_space_mask": "free_space_closed.png",
            "distance_band_mask": "distance_band_mask.png",
            "skeleton": "skeleton.png",
            "backbone_mask": "backbone_mask.png",
            "corridor_core_mask": "corridor_core_mask.png",
            "room_pruned_mask": "room_pruned_mask.png",
            "scored_corridor_mask": "scored_corridor_mask.png",
        }

        mask_path = output_dir / required["corridor_mask"]
        cv2.imwrite(str(mask_path), stages["corridor_mask"])
        artifact_paths["corridor_mask"] = str(mask_path)

        overlay = self._build_overlay(cv2=cv2, gray=gray, corridor_mask=stages["corridor_mask"])
        overlay_path = output_dir / required["corridor_overlay"]
        cv2.imwrite(str(overlay_path), overlay)
        artifact_paths["corridor_overlay"] = str(overlay_path)

        debug_payload = {
            "source_id": source_id,
            "warnings": warnings,
            "metrics": metrics,
            "artifacts": {},
        }

        if self.config.debug_artifacts:
            for key, filename in optional.items():
                path = output_dir / filename
                cv2.imwrite(str(path), stages[key])
                artifact_paths[key] = str(path)

        debug_payload["artifacts"] = artifact_paths
        debug_path = output_dir / required["corridor_debug"]
        debug_path.write_text(json.dumps(debug_payload, indent=2), encoding="utf-8")
        artifact_paths["corridor_debug"] = str(debug_path)
        return artifact_paths

    def _build_overlay(self, *, cv2, gray, corridor_mask):
        overlay = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
        tint = overlay.copy()
        tint[corridor_mask > 0] = (60, 200, 80)
        return cv2.addWeighted(overlay, 0.65, tint, 0.35, 0)
