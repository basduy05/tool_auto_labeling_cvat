"""Download the pinned BDD100K YOLO11s checkpoint; verify SHA before installation.
Does not load a model, infer, train, or write CVAT. Existing different weights are preserved.
"""
import hashlib
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
SHA = 'a4747292648f37f68ab997bea65a36391c41356f35e309a9f3d2eb1d3ea8d8e3'
URL = 'https://huggingface.co/dronefreak/bdd100k-yolo11s/resolve/4d1c0088a4c4911c2b27b79223f14ef575523d3b/best.pt'


def main():
    target = ROOT / 'runs/ace_generators/bdd100k_yolo11s.pt'
    if target.exists():
        if hashlib.sha256(target.read_bytes()).hexdigest() != SHA:
            raise RuntimeError('Existing checkpoint differs; preserved without overwrite.')
        print('Verified existing YOLO11s:', target)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix('.download')
    digest = hashlib.sha256()
    with urllib.request.urlopen(URL, timeout=90) as response, part.open('wb') as output:
        while chunk := response.read(1024 * 1024):
            digest.update(chunk)
            output.write(chunk)
    if digest.hexdigest() != SHA:
        raise RuntimeError('Download SHA mismatch; not installed. Download retained for inspection.')
    part.replace(target)
    print('Installed verified YOLO11s:', target)
    print('SHA256:', SHA)


if __name__ == '__main__':
    main()
