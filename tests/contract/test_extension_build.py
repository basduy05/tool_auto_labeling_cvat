"""Exercise release/build against a throwaway checkout, never the real version."""
import contextlib
import io
import json
import shutil
import uuid
import zipfile
from pathlib import Path

import pytest

from tools import bump_version
from tools.build import extension as builder

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.contract


@pytest.fixture
def checkout(monkeypatch):
    # mkdir inherits Windows ACLs; pytest tmp_path's mode 0700 is unavailable
    # under some managed Windows sandboxes.
    base = ROOT / "scratch"
    base.mkdir(exist_ok=True)
    folder = base / ("refactor-test-" + uuid.uuid4().hex)
    folder.mkdir()
    try:
        for name in ("extension", "web_client"):
            shutil.copytree(ROOT / name, folder / name)
        for name in ("VERSION", "README.md", "CHANGELOG.md"):
            shutil.copyfile(ROOT / name, folder / name)
        (folder / "AutoCVAT_Extension").mkdir()
        local_config = folder / "AutoCVAT_Extension/project_config.json"
        local_config.write_text('{"local_only":"preserve-installed-config"}', encoding="utf-8")
        for name, value in {"ROOT": folder, "SOURCE": folder / "web_client/devtools_snippet.js",
            "SOURCE_MANIFEST": folder / "web_client/sources.json",
            "COPIES": [folder / "extension/bundle.js", folder / "AutoCVAT_Extension/bundle.js"],
            "USERSCRIPT": folder / "web_client/autocvat_widget.user.js", "ZIP": folder / "releases/AutoCVAT_Extension.zip",
            "MANIFEST": folder / "web_client/bundle_manifest.json"}.items():
            monkeypatch.setattr(builder, name, value)
        monkeypatch.setattr(bump_version, "ROOT", folder)
        yield folder
    finally:
        assert folder.resolve().parent == base.resolve()
        shutil.rmtree(folder)


def test_all_distributions_deterministic_and_portable(checkout):
    config = (checkout / "AutoCVAT_Extension/project_config.json").read_bytes()
    header, _ = builder.userscript_parts(builder.USERSCRIPT.read_bytes())
    with contextlib.redirect_stdout(io.StringIO()):
        builder.main([])
        first = builder.ZIP.read_bytes()
        builder.main([])
        builder.main(["--check"])
    assert builder.ZIP.read_bytes() == first
    assert builder.userscript_parts(builder.USERSCRIPT.read_bytes())[0] == header
    assert (checkout / "AutoCVAT_Extension/project_config.json").read_bytes() == config
    with zipfile.ZipFile(builder.ZIP) as archive:
        assert json.loads(archive.read("project_config.json")) == {}
    original = builder.SOURCE.read_bytes()
    builder.source_parts()[0].write_bytes(builder.source_parts()[0].read_bytes() + b"\n// modified\n")
    with pytest.raises(SystemExit, match="stale"):
        builder.main(["--check"])
    assert builder.SOURCE.read_bytes() == original, "--check must be read-only"


def test_version_bump_uses_sources_and_retains_old_archives(checkout):
    archive = checkout / "AutoCVAT_Extension_v0.0.1.zip"
    archive.write_bytes(b"retained-history")
    with contextlib.redirect_stdout(io.StringIO()):
        builder.main([])
        bump_version.main(["2.99.1", "-m", "Temporary checkout regression"])
        builder.main(["--check"])
    assert (checkout / "VERSION").read_text().strip() == "2.99.1"
    assert archive.read_bytes() == b"retained-history"
    assert (checkout / "releases/AutoCVAT_Extension_v2.99.1.zip").is_file()
    assert "2.99.1" in builder.source_parts()[0].read_text(encoding="utf-8-sig")
    assert "v2.99.1" in (checkout / "README.md").read_text(encoding="utf-8")
