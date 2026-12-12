"""Which speech models are on this computer, and which one stands in when yours can't be downloaded."""

import pytest

from voicetype import models, service
from voicetype.engine import DownloadFailed

from test_service import FakeEngine, ready, request, svc  # noqa: F401


def put(models_dir, name, mb=1):
    snap = models_dir / ("models--" + models._repo(name).replace("/", "--")) / "snapshots" / "abc"
    snap.mkdir(parents=True)
    (snap / "model.bin").write_bytes(b"\0" * (mb * 1_000_000))


@pytest.fixture
def mdir(tmp_path, monkeypatch):
    monkeypatch.delenv("VOICETYPE_BUNDLED_MODELS", raising=False)
    d = tmp_path / "models"
    d.mkdir()
    return d


def test_lists_what_is_downloaded(mdir):
    put(mdir, "base.en", 2)
    put(mdir, "small")
    (mdir / "models--Systran--faster-whisper-tiny").mkdir()  # an interrupted download: no model.bin
    have = {m["name"]: m for m in models.downloaded(mdir)}
    assert set(have) == {"base.en", "small"}
    assert have["base.en"]["mb"] == 2
    assert have["small"]["label"] == "Accurate · all languages"


def test_stand_in_can_hear_the_language(mdir):
    put(mdir, "base.en")
    put(mdir, "tiny")
    # French: English-only models can't do it
    assert models.stand_in("small", "fr", mdir) == "tiny"
    # English: the nearest accuracy wins, any model will do
    assert models.stand_in("small.en", "en", mdir) == "base.en"
    put(mdir, "base")
    assert models.stand_in("small.en", "en", mdir) == "base.en"  # same accuracy: English-only preferred
    assert models.stand_in("small", "fr", mdir) == "base"
    assert models.stand_in("small", "fr", mdir / "nothing") is None


def test_delete(mdir):
    put(mdir, "tiny")
    models.delete("tiny", mdir)
    assert models.downloaded(mdir) == []
    with pytest.raises(FileNotFoundError):
        models.delete("tiny", mdir)


def test_engine_uses_a_downloaded_model_when_yours_cant_be_fetched(svc, mdir, monkeypatch):  # noqa: F811
    put(mdir, "base")
    svc.args.models_dir = str(mdir)
    svc.args.model, svc.args.language = "small", "fr"
    made = []

    def make_engine(a):
        e = FakeEngine(model=a.model)
        e.language = a.language
        if a.model == "small":
            def fail(on_status=None):
                raise DownloadFailed("Couldn't download the speech model.")
            e.load = fail
        made.append(e)
        return e

    monkeypatch.setattr(service, "make_engine", make_engine)
    assert ready(svc)["state"] == "idle"
    assert (svc.engine.model_name, svc.engine.language) == ("base", "fr")
    warn = svc.out.wait(lambda m: m.get("event") == "text" and m.get("kind") == "warn")
    assert "Balanced" in warn["text"] and "no internet" in warn["text"]
    assert svc.args.model == "small"  # your choice is kept, so it's tried again next time

    got = request(svc, {"cmd": "models", "language": "fr", "accuracy": "small"})["result"]
    assert got["active"] == "base" and got["wanted"]["name"] == "small" and not got["wanted"]["downloaded"]
    assert [m["active"] for m in got["models"]] == [True]
    assert "in use" in request(svc, {"cmd": "delete_model", "name": "base"})["error"]


def test_nothing_to_stand_in_is_still_an_error(svc, mdir, monkeypatch):  # noqa: F811
    svc.args.models_dir = str(mdir)

    def make_engine(a):
        e = FakeEngine(model=a.model)
        e.load = lambda on_status=None: (_ for _ in ()).throw(DownloadFailed("Couldn't download the speech model."))
        return e

    monkeypatch.setattr(service, "make_engine", make_engine)
    st = ready(svc)
    assert st["state"] == "error" and "download" in st["detail"]


def test_download_reports_and_switches_over(svc, mdir, monkeypatch):  # noqa: F811
    svc.args.models_dir = str(mdir)
    ready(svc)
    monkeypatch.setattr(models, "download", lambda name, d, on_progress: (on_progress("50%"), put(mdir, name)))
    assert request(svc, {"cmd": "download_model", "name": "tiny"})["ok"]
    svc.out.wait(lambda m: m.get("event") == "models" and m.get("done") == "tiny")
    assert svc.out.find(lambda m: m.get("event") == "models" and (m.get("downloading") or {}).get("progress") == "50%")
    assert models.is_downloaded("tiny", mdir)
    assert "doesn't know" in request(svc, {"cmd": "download_model", "name": "../../x"})["error"]
