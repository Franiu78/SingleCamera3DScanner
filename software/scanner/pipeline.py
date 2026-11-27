"""Orkiestrator rekonstrukcji: jedna lub kilka serii w joint/separate/auto."""
from __future__ import annotations
import math
import shutil
from pathlib import Path

from .config import Config
from .reconstruction import masking, sfm, mvs, meshing
from .utils.common import images_in, ply_counts
from .utils.report import Report


def process_collection(colmap: Path, work: Path, sources: list[Path],
                       cfg: Config, session, report: Report, label: str) -> dict:
    """Przetwarza wybraną grupę zdjęć; nie niszczy oryginalnych obrazów."""
    images = work / "images"
    images.mkdir(parents=True, exist_ok=False)
    for src in sources:
        target = images / src.name
        if target.exists():
            raise RuntimeError(f"Powtarzajaca sie nazwa pliku: {src.name}")
        shutil.copy2(src, target)
    expected = len(sources)
    if expected < 8:
        raise RuntimeError("Za malo zdjęć do tego testu SfM (minimum 8)")
    logs = work / "logs"
    masks = work / "masks_sfm"
    db = work / "database.db"
    sparse = work / "sparse"
    dense = work / "dense"
    prefix = f"{label}_"
    with report.stage(prefix + "masks_sfm"):
        masking.generate_masks(images, masks, cfg, session)
    with report.stage(prefix + "extract"):
        sfm.extract(colmap, db, images, masks, logs, cfg)
    with report.stage(prefix + "match"):
        sfm.match(colmap, db, logs)
    with report.stage(prefix + "sfm"):
        sparse_model, stats = sfm.reconstruct(colmap, db, images, sparse, logs, expected, cfg)
    with report.stage(prefix + "undistort"):
        mvs.undistort(colmap, images, sparse_model, dense, logs)
    if not images_in(dense / "images"):
        raise RuntimeError("COLMAP nie wygenerowal dense/images")
    with report.stage(prefix + "stereo"):
        mvs.stereo(colmap, dense, logs)
    masks_mvs = dense / "masks_mvs"
    with report.stage(prefix + "masks_mvs"):
        masking.generate_masks(dense / "images", masks_mvs, cfg, session)
    fused = dense / "fused_masked.ply"
    with report.stage(prefix + "fusion"):
        mvs.fusion(colmap, dense, masks_mvs, fused, logs)
    points, _ = ply_counts(fused)
    if points < cfg.min_fused_points:
        raise RuntimeError(f"MVS ma tylko {points} punktow. Nie tworzę pozornej siatki.")
    mesh = dense / "mesh_poisson.ply"
    with report.stage(prefix + "meshing"):
        meshing.poisson(colmap, fused, mesh, logs, cfg)
    verts, faces = ply_counts(mesh)
    if faces < cfg.min_mesh_faces:
        raise RuntimeError(f"Poisson wygenerowal tylko {faces} ścian. Niewystarczający model.")
    result = {"label": label, "status": "DONE", "registered_images": stats["registered_images"],
              "input_images": expected, "registered_ratio": stats["registered_ratio"],
              "series_coverage": stats.get("series_coverage"),
              "sparse_points": stats["sparse_points"],
              "reprojection_error_px": stats["mean_reprojection_error_px"],
              "dense_points": points, "mesh_vertices": verts, "mesh_faces": faces,
              "cloud": str(fused), "mesh": str(mesh), "work": str(work)}
    report.data["reconstructions"].append(result)
    report.save()
    return result


def process_scan(root: Path, cfg: Config, report: Report,
                 reconstruction: str) -> list[dict]:
    sources = images_in(root / "images")
    if not sources:
        raise RuntimeError(f"Brak zdjęć w {root/'images'}")
    from .reconstruction.masking import create_session
    session = create_session(cfg)
    recon_root = root / "reconstructions"
    recon_root.mkdir(exist_ok=True)
    series = report.data.get("series") or []
    # W starych zdjęciach z v0.1 moglo nie byc series.json.
    if not series:
        series = [{"number": 1, "change": "unknown", "files": [p.name for p in sources]}]
    if reconstruction == "auto":
        reconstruction = "auto" if len(series) > 1 else "joint"
    outputs = []
    if reconstruction in ("joint", "auto"):
        try:
            outputs.append(process_collection(cfg.colmap, recon_root / "joint", sources,
                                              cfg, session, report, "joint"))
            return outputs
        except Exception as exc:
            if reconstruction != "auto" or len(series) <= 1:
                raise
            print("\nUWAGA: Wspolny model nieudany. "
                  f"Powod: {exc}\nPrzechodzę na osobne modele serii. "
                  "Nie będą jeszcze wyrównane w jeden obiekt.", flush=True)
            report.data["joint_attempt"] = {"status": "FAILED", "reason": str(exc)}
            report.save()
    for entry in series:
        seq = entry["number"]
        names = entry["files"]
        files = [root / "images" / name for name in names]
        missing = [str(p) for p in files if not p.is_file()]
        if missing:
            raise FileNotFoundError(f"Brak zdjęć serii {seq}: {missing[:3]}")
        outputs.append(process_collection(cfg.colmap, recon_root / f"series_{seq:02d}",
                                          files, cfg, session, report, f"series_{seq:02d}"))
    return outputs
