"""SfM: SIFT, exhaustive matching, mapper i kontrola jakości rejestracji."""
from __future__ import annotations
from pathlib import Path
from ..config import Config
from ..utils.colmap import run, sparse_statistics
from ..utils.common import images_in
from collections import Counter


def extract(colmap: Path, db: Path, images: Path, masks: Path,
            logs: Path, cfg: Config) -> None:
    args = ["feature_extractor", "--database_path", str(db),
            "--image_path", str(images),
            "--ImageReader.camera_model", cfg.camera_model,
            "--ImageReader.single_camera", "1" if cfg.single_camera else "0",
            "--ImageReader.mask_path", str(masks),
            "--FeatureExtraction.use_gpu", "1",
            "--SiftExtraction.max_num_features", "8192"]
    # Zachowujemy domyślny próg v0.1, chyba że jawnie zmieniono go w konfiguracji.
    if cfg.sift_peak_threshold != 0.00667:
        args += ["--SiftExtraction.peak_threshold", str(cfg.sift_peak_threshold)]
    run(colmap, "extract", args, logs)


def match(colmap: Path, db: Path, logs: Path) -> None:
    run(colmap, "match", ["exhaustive_matcher", "--database_path", str(db),
                             "--FeatureMatching.use_gpu", "1",
                             "--FeatureMatching.guided_matching", "1"], logs)


def reconstruct(colmap: Path, db: Path, images: Path, sparse: Path,
                logs: Path, expected: int, cfg: Config) -> tuple[Path, dict]:
    sparse.mkdir(parents=True, exist_ok=True)
    run(colmap, "mapper", ["mapper", "--database_path", str(db),
                            "--image_path", str(images),
                            "--output_path", str(sparse)], logs)
    models = [p for p in sparse.iterdir() if p.is_dir() and (p / "cameras.bin").is_file()
              and (p / "images.bin").is_file()]
    if not models:
        raise RuntimeError("COLMAP nie wygenerowal zadnego modelu SfM")
    evaluated = []
    for p in models:
        info = sparse_statistics(run(colmap, f"analyze_{p.name}",
                                     ["model_analyzer", "--path", str(p)], logs))
        evaluated.append((info["registered_images"], p, info))
    registered, selected, stats = max(evaluated, key=lambda item: item[0])
    stats["input_images"] = expected
    stats["registered_ratio"] = round(registered / expected, 4)
    print(f"SfM: {registered}/{expected} zdjec zarejestrowanych, "
          f"punkty: {stats['sparse_points']}, błąd: {stats['mean_reprojection_error_px']}px", flush=True)
    if registered / expected < cfg.min_registration_ratio:
        raise RuntimeError(
            f"SfM: zarejestrowano tylko {registered}/{expected} zdjec "
            f"({registered/expected:.1%}), próg {cfg.min_registration_ratio:.0%}. "
            "Nie uruchamiam MVS na niepełnym modelu. Przy odwróconej figurce "
            "spróbuj --reconstruction separate."
        )
    # Wieloseryjne SfM: weryfikuj, czy COLMAP nie zarejestrowal tylko jednej serii.
    input_groups = Counter(p.name.split("_", 1)[0] for p in images_in(images)
                           if p.name.startswith("s") and "_" in p.name)
    if len(input_groups) > 1:
        txt = sparse / "model_export_txt"
        txt.mkdir(exist_ok=True)
        run(colmap, "export_registered", ["model_converter", "--input_path", str(selected),
                                           "--output_path", str(txt), "--output_type", "TXT"], logs)
        images_txt = txt / "images.txt"
        if not images_txt.is_file():
            raise RuntimeError("COLMAP nie wygenerowal images.txt dla kontroli wielu serii")
        # images.txt: jeden wpis naglowkowy obrazu + linia punktow 2D.
        data_lines = [line for line in images_txt.read_text(encoding="utf-8").splitlines()
                      if not line.startswith("#")]
        registered_names = set()
        for i in range(0, len(data_lines), 2):
            tokens = data_lines[i].split(maxsplit=9)
            if len(tokens) >= 10 and tokens[0].isdigit():
                registered_names.add(tokens[9].strip())
        if not registered_names:
            raise RuntimeError("Nie udalo sie odczytac listy zarejestrowanych obrazow")
        series_coverage = {}
        for prefix, total in input_groups.items():
            count = sum(name.startswith(prefix + "_") for name in registered_names)
            series_coverage[prefix] = {"registered": count, "expected": total}
            if count / total < cfg.min_registration_ratio:
                raise RuntimeError(
                    f"Model wspolny pominął duza czesc serii {prefix}: "
                    f"{count}/{total}. Potrzebne niezalezne modele i pozniejsze wyrównanie."
                )
        stats["series_coverage"] = series_coverage
    return selected, stats
