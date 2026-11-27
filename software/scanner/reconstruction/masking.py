"""Maski binarne U2Net dla SfM i ponownie dla undistorted MVS."""
from pathlib import Path
from ..config import Config
from ..utils.common import images_in


def create_session(cfg: Config):
    from rembg import new_session
    print(f"Laduje model segmentacji: {cfg.mask_model}", flush=True)
    return new_session(cfg.mask_model)


def generate_masks(images: Path, destination: Path, cfg: Config, session) -> int:
    from PIL import Image, ImageFilter
    from rembg import remove
    files = images_in(images)
    if not files:
        raise RuntimeError(f"Brak zdjęć w: {images}")
    destination.mkdir(parents=True, exist_ok=True)
    for index, image_path in enumerate(files, 1):
        with Image.open(image_path) as im:
            rgb = im.convert("RGB")
        mask = remove(rgb, session=session, only_mask=True).convert("L")
        mask = mask.point(lambda x: 255 if x > cfg.mask_threshold else 0)
        if cfg.mask_dilation > 1:
            mask = mask.filter(ImageFilter.MaxFilter(cfg.mask_dilation))
        white_pixels = mask.histogram()[255]
        coverage = white_pixels / (mask.width * mask.height)
        if not (0.005 < coverage < 0.85):
            raise RuntimeError(f"Podejrzana maska {image_path.name}: {coverage:.1%} bieli")
        target = destination / (image_path.name + ".png")
        mask.save(target)
        print(f"MASKA {index:02}/{len(files)} {target.name} ({coverage:.1%} bieli)", flush=True)
    return len(files)
