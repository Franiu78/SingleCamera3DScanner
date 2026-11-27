from pathlib import Path
from ..config import Config
from ..utils.colmap import run


def poisson(colmap: Path, fused: Path, output: Path,
            logs: Path, cfg: Config) -> None:
    run(colmap, "poisson", ["poisson_mesher", "--input_path", str(fused),
                            "--output_path", str(output),
                            "--PoissonMeshing.trim", str(cfg.poisson_trim),
                            "--PoissonMeshing.depth", str(cfg.poisson_depth),
                            "--PoissonMeshing.color", "1"], logs)
