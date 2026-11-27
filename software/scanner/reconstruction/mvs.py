from pathlib import Path
from ..config import Config
from ..utils.colmap import run


def undistort(colmap: Path, images: Path, sparse: Path, dense: Path,
              logs: Path) -> None:
    run(colmap, "undistort", ["image_undistorter", "--image_path", str(images),
                              "--input_path", str(sparse), "--output_path", str(dense),
                              "--output_type", "COLMAP", "--max_image_size", "2000"], logs)


def stereo(colmap: Path, dense: Path, logs: Path) -> None:
    run(colmap, "stereo", ["patch_match_stereo", "--workspace_path", str(dense),
                           "--workspace_format", "COLMAP",
                           "--PatchMatchStereo.geom_consistency", "1",
                           "--PatchMatchStereo.max_image_size", "2000"], logs)


def fusion(colmap: Path, dense: Path, masks: Path, output: Path,
           logs: Path) -> None:
    run(colmap, "fusion", ["stereo_fusion", "--workspace_path", str(dense),
                           "--workspace_format", "COLMAP", "--input_type", "geometric",
                           "--output_path", str(output),
                           "--StereoFusion.mask_path", str(masks)], logs)
