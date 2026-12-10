"""Portable P2 code bundle, explicitly excluding images, labels, weights and local configs."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from tools.bdd_to_yolo import ROOT
from tools.p2.handoff import digest, require


def package_code(output):
    output = Path(output).resolve()
    require(not output.exists(), "Code ZIP already exists; choose a new name")
    paths = [ROOT / n for n in ("tools/pal_al_loop.py", "tools/bdd_to_yolo.py",
             "tools/validate_pal_contract.py", "configs/m31/scope_bdd10.json",
             "requirements/p2-data.txt", "requirements/p2-train.txt",
             "notebooks/P2_PAL_Colab.ipynb", "notebooks/P2_PAL_Kaggle.ipynb",
             "docs/runbooks/P2_Train_and_Handoff.md",
             "docs/runbooks/P4_To_P2_Request.md", "data/BDD100K_DATA_LICENSE.rst")]
    for folder, pattern in (("tools/p2", "*.py"), ("tools/baselines", "*.py"),
                            ("m31/schema/pal_v1", "*.json")):
        paths += sorted((ROOT / folder).glob(pattern))
    require(all(p.is_file() for p in paths), "Missing source/runbook/notebook needed by P2 code ZIP")
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, "x", ZIP_DEFLATED) as z:
        for path in paths:
            z.write(path, path.relative_to(ROOT).as_posix())
    return {"status": "packaged_code_only", "files": len(paths), "sha256": digest(output)}
