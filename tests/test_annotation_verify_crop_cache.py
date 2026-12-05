"""The verifier must not decode a full huge frame once per candidate box.

The 15,224x5,583 frames are ~255 MB decoded; `convert("RGB")` makes a second
full-size copy, and 10 workers each doing that exhausted a 16 GB machine at
2,109 of 4,596 boxes. The fix is a bounded shared cache of decoded frames:
cutting a crop is serialized under a lock, while the VLM call stays parallel.
"""

import sys
from pathlib import Path

from PIL import Image

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))
import verify  # noqa: E402


def make_frames(tmp_path):
    for name, colour in (("a.jpg", (255, 0, 0)), ("b.jpg", (0, 0, 255)),
                         ("c.jpg", (0, 255, 0))):
        Image.new("RGB", (60, 60), colour).save(tmp_path / name)


def test_crop_produces_the_same_bytes_as_a_direct_crop(tmp_path):
    make_frames(tmp_path)
    cache = verify.ImageCropCache(str(tmp_path), max_images=2)
    got = cache.crop_b64("a.jpg", [10, 10, 30, 30], pad=0.25, zoom=2)
    src = Image.open(tmp_path / "a.jpg")
    want = verify.crop_b64(src, [10, 10, 30, 30], pad=0.25, zoom=2)
    assert got == want


def test_decoded_frames_are_bounded_to_the_configured_maximum(tmp_path):
    make_frames(tmp_path)
    cache = verify.ImageCropCache(str(tmp_path), max_images=2)
    for name in ("a.jpg", "b.jpg", "c.jpg"):
        cache.crop_b64(name, [10, 10, 30, 30])
    assert len(cache._images) == 2
    assert set(cache._images) == {"b.jpg", "c.jpg"}


def test_same_frame_is_decoded_once_but_distinct_frames_are_decoded(tmp_path, monkeypatch):
    make_frames(tmp_path)
    cache = verify.ImageCropCache(str(tmp_path), max_images=2)
    opens = []
    real_open = Image.open

    def counting_open(path):
        opens.append(Path(path).name)
        return real_open(path)

    monkeypatch.setattr(verify.Image, "open", counting_open)
    for _ in range(3):
        cache.crop_b64("a.jpg", [10, 10, 30, 30])
    assert opens.count("a.jpg") == 1
    cache.crop_b64("b.jpg", [10, 10, 30, 30])
    assert opens == ["a.jpg", "b.jpg"]
