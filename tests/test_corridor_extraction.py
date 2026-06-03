from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app.domain.floor.corridor_extraction import CorridorExtractionConfig, OpenCvCorridorExtractor
from app.domain.floor.room_extraction import RoomExtractionDependencyError
from scripts.extract_corridors import main as extract_corridors_main


class CorridorExtractionTests(unittest.TestCase):
    def setUp(self):
        self.extractor = OpenCvCorridorExtractor(
            config=CorridorExtractionConfig(
                wall_gap_closing_px=5,
                doorway_suppression_px=9,
                narrow_neck_opening_px=9,
                debug_artifacts=True,
            )
        )
        try:
            self.cv2, self.np = self.extractor.room_extractor._load_cv2()
        except RoomExtractionDependencyError as exc:
            self.skipTest(str(exc))

    def test_extract_raises_on_unreadable_image(self):
        with self.assertRaises(ValueError):
            self.extractor.extract(image_path=Path("/tmp/does-not-exist-floorplan.png"))

    def test_interior_isolation_suppresses_exterior_background(self):
        wall_mask = self.np.zeros((80, 100), dtype=self.np.uint8)
        self.cv2.rectangle(wall_mask, (10, 10), (90, 70), 255, 3)

        interior = self.extractor._isolate_building_interior(cv2=self.cv2, np=self.np, wall_mask=wall_mask)

        self.assertEqual(int(interior[0, 0]), 0)
        self.assertEqual(int(interior[79, 99]), 0)
        self.assertGreater(int(interior[40, 50]), 0)

    def test_wall_gap_suppression_closes_doorway_leak(self):
        wall_mask = self.np.zeros((80, 120), dtype=self.np.uint8)
        self.cv2.rectangle(wall_mask, (10, 10), (110, 70), 255, 2)
        wall_mask[39:42, 58:63] = 0

        suppressed = self.extractor._suppress_wall_gaps(cv2=self.cv2, wall_mask=wall_mask)

        self.assertGreater(int(suppressed[40, 60]), 0)

    def test_width_band_filter_rejects_thin_noise_and_wide_blob(self):
        interior_free = self.np.zeros((120, 160), dtype=self.np.uint8)
        interior_free[15:18, 20:70] = 255
        interior_free[45:57, 20:140] = 255
        interior_free[75:110, 85:150] = 255
        distance_map = self.cv2.distanceTransform(interior_free, self.cv2.DIST_L2, 3)

        mask = self.extractor._build_width_band_mask(
            cv2=self.cv2,
            np=self.np,
            interior_free_space=interior_free,
            distance_map=distance_map,
            width=160,
            height=120,
        )

        self.assertEqual(int(mask[16, 40]), 0)
        self.assertGreater(int(mask[50, 80]), 0)
        self.assertEqual(int(mask[92, 120]), 0)

    def test_skeleton_pruning_removes_short_stub(self):
        skeleton = self.np.zeros((80, 80), dtype=self.np.uint8)
        skeleton[40, 10:65] = 255
        skeleton[38:41, 30] = 255
        distance_map = self.np.full((80, 80), 5.0, dtype=self.np.float32)

        pruned = self.extractor._prune_skeleton(
            cv2=self.cv2,
            np=self.np,
            skeleton=skeleton,
            distance_map=distance_map,
            width=80,
            height=80,
        )

        self.assertGreater(int(pruned[40, 50]), 0)
        self.assertEqual(int(pruned[38, 30]), 0)

    def test_room_mouth_pruning_reduces_blob_attached_by_narrow_neck(self):
        width_band_mask = self.np.zeros((140, 200), dtype=self.np.uint8)
        width_band_mask[60:72, 20:150] = 255
        width_band_mask[58:74, 145:151] = 255
        width_band_mask[35:100, 150:195] = 255
        backbone_mask = self.np.zeros_like(width_band_mask)
        backbone_mask[66, 25:145] = 255

        room_pruned = self.extractor._prune_room_mouths(
            cv2=self.cv2,
            np=self.np,
            width_band_mask=width_band_mask,
            backbone_mask=backbone_mask,
            width=200,
            height=140,
        )

        self.assertGreater(int(room_pruned[66, 80]), 0)
        self.assertEqual(int(room_pruned[66, 180]), 0)

    def test_final_reconstruction_expands_backbone_to_area_mask(self):
        room_pruned = self.np.zeros((120, 180), dtype=self.np.uint8)
        room_pruned[55:66, 20:150] = 255
        backbone_mask = self.np.zeros_like(room_pruned)
        backbone_mask[60, 30:140] = 255
        interior_free = self.np.zeros_like(room_pruned)
        interior_free[48:74, 15:160] = 255
        distance_map = self.cv2.distanceTransform(interior_free, self.cv2.DIST_L2, 3)

        corridor_mask = self.extractor._reconstruct_corridor_mask(
            cv2=self.cv2,
            np=self.np,
            room_pruned_mask=room_pruned,
            backbone_mask=backbone_mask,
            interior_free_space=interior_free,
            distance_map=distance_map,
            width=180,
            height=120,
        )

        self.assertGreater(self.cv2.countNonZero(corridor_mask), self.cv2.countNonZero(backbone_mask))
        self.assertGreater(int(corridor_mask[60, 100]), 0)

    def test_script_writes_corridor_artifacts_for_real_floorplan(self):
        floorplan_path = Path(__file__).resolve().parent.parent / "data" / "floors" / "u_u" / "floorplan.png"
        self.assertTrue(floorplan_path.exists(), "Expected test floorplan fixture to exist.")

        with TemporaryDirectory() as tmp:
            exit_code = extract_corridors_main(
                [
                    "--image",
                    str(floorplan_path),
                    "--output-dir",
                    tmp,
                    "--debug",
                ]
            )

            self.assertEqual(exit_code, 0)
            self.assertTrue((Path(tmp) / "corridor_mask.png").exists())
            self.assertTrue((Path(tmp) / "corridor_overlay.png").exists())
            self.assertTrue((Path(tmp) / "corridor_debug.json").exists())

            mask = self.cv2.imread(str(Path(tmp) / "corridor_mask.png"), self.cv2.IMREAD_GRAYSCALE)
            self.assertIsNotNone(mask)
            self.assertGreater(self.cv2.countNonZero(mask), 0)


if __name__ == "__main__":
    unittest.main()
