"""Exercise shared page protection on independent copies of the real probes."""
from dataclasses import replace
from pathlib import Path
import shutil
import pytest

from hpr.snapshot import GAME_EXE, make_snapshot, Snapshot, digest
from hpr.vault import Change, Vault, Conflict, CATEGORY, RESOURCE
from hpr import category_icon as icons, decals

ROOT = Path(__file__).resolve().parents[1]
PAGE = "DECALLIBRARY/CAT_10_0_UI.BIN"
TARGET = "DECALLIBRARY/TEX_1286750_1286751_DL.BIN"


@pytest.fixture
def guard(tmp_path, monkeypatch):
    import hpr.vault
    monkeypatch.setattr(hpr.vault, "running", lambda: False)
    home = tmp_path / "test"
    (home / "DECALLIBRARY").mkdir(parents=True)
    initial = ROOT / "backup/2027-01-01"
    if not (initial / "game" / PAGE).is_file():
        pytest.skip("本地接管前版本不可用")
    (home / GAME_EXE).write_bytes(b"independent test")
    changes = []
    for rel in (PAGE, TARGET):
        src = ROOT / "tmp/decals/cat-probe" / Path(rel).name
        if not src.is_file():
            pytest.skip("本机对照样本不可用")
        dst = home / rel
        shutil.copyfile(initial / "game" / rel, dst)
        changes.append(Change(rel, src, digest(dst), digest(src), icon_ids=(1286792,) if rel == PAGE else ()))
    dest = tmp_path / "safety"
    make_snapshot(dest, {"game": home})
    return Vault(Snapshot(dest), home, tmp_path / "work"), changes


def check(rel, candidate, base):
    assert rel == TARGET
    decals.validate(candidate, base, allow_icon=True)


def test_category_not_a_generic_target():
    assert CATEGORY.fullmatch(PAGE) and not RESOURCE.fullmatch(PAGE)
    assert not CATEGORY.fullmatch("DECALLIBRARY/ICO_10_0_UI.BIN")
    assert not CATEGORY.fullmatch(PAGE + "/../" + PAGE)


def test_page_transaction_exact_undo(guard):
    vault, changes = guard
    log = vault.commit(changes, "C5 T4", check)
    assert log["items"][0]["icon_ids"] == [1286792]
    assert icons.diff(vault.target(PAGE), vault.base.verified_file(PAGE)) == (1286792,)
    for r in "DM":
        assert icons.export(vault.target(TARGET), r, fmt="DDS") == icons.export(vault.base.verified_file(TARGET), r, fmt="DDS")
    assert icons.export(vault.target(TARGET)) != icons.export(vault.base.verified_file(TARGET))
    vault.commit([vault.previous(log["id"], c.rel) for c in changes], "undo", check)
    assert vault.base.verify(live=True) == []


def test_distinct_slot_restrictions(guard):
    v, (page, item) = guard
    with pytest.raises(Conflict, match="选择页"):
        v.commit([replace(page, icon_ids=())], "no id", check)
    with pytest.raises(decals.DecalError, match="未授权"):
        v.commit([item, replace(page, icon_ids=(1286789,))], "wrong id", check)
    assert not v.history()
    assert v.base.verify(live=True) == []
    v.commit([page], "C5", check)
    mixed = v.root / "pages"
    mixed.write_bytes(icons.sync(v.target(PAGE), [item.source]))
    v.commit([Change(PAGE, mixed, page.output, digest(mixed), icon_ids=(1286789,))], "T4", check)
    with pytest.raises(decals.DecalError, match="未授权"):
        v.commit([replace(v.baseline(PAGE, digest(mixed)), icon_ids=page.icon_ids)], "unsafe", check)
    assert digest(v.target(PAGE)) == digest(mixed)
    v.commit([replace(v.baseline(PAGE, digest(mixed)), icon_ids=(1286789,1286792))], "both", check)
    assert v.base.verify(live=True) == []


def test_page_reverts_on_tex_failure(guard, monkeypatch):
    v, changes = guard
    install = v._install

    def fail(staged, target, *hashes):
        if target == v.game / TARGET:
            raise PermissionError("test collision")
        install(staged, target, *hashes)

    monkeypatch.setattr(v, "_install", fail)
    with pytest.raises(PermissionError):
        v.commit(changes, "rollback", check)
    assert v.history()[0]["state"] == "rolled_back"
    assert v.base.verify(live=True) == []

