import json
from pathlib import Path
import pytest
from kuku.live import END_OF_FILE
from kuku.recut import recut_all, recut_episode


class DummyGitHub:
    def __init__(self):
        self.releases = {
            "saade-514": {
                "id": 1,
                "name": "Kahe vahel",
                "assets": [
                    {
                        "id": 100,
                        "name": "1792141202.mp3",
                        "browser_download_url": "https://gh/download/1792141202.mp3",
                        "label": "Kahe vahel (16.10.2026)",
                    }
                ],
            }
        }
        self.deleted_assets = []
        self.uploaded = []
        self.events = []

    def find_release(self, tag):
        return self.releases.get(tag)

    def list_assets(self, release):
        return {a["name"]: a for a in release.get("assets", [])}

    def delete_asset(self, asset_id):
        self.deleted_assets.append(asset_id)
        self.events.append(("kustuta", asset_id))

    def rename_asset(self, asset_id, name):
        self.events.append(("nimeta", name))
        return {"id": asset_id, "name": name, "browser_download_url": f"https://gh/download/{name}"}

    def upload_asset(self, release, path, name, label):
        self.uploaded.append((release["id"], path, name, label))
        self.events.append(("lae", name))
        return {
            "id": 200,
            "name": name,
            "browser_download_url": f"https://gh/download/{name}",
            "label": label,
        }


def test_recut_episode_downloads_cuts_reuploads_and_updates_library(monkeypatch, tmp_path):
    # Mock download_func and remove_ads
    downloaded = []

    def mock_download(url, dest):
        downloaded.append((url, dest))
        Path(dest).write_bytes(b"dummy_data_160000_bytes" + b"\0" * 160000)

    cuts = []

    def mock_remove_ads(inp, outp, intervals):
        cuts.append((inp, outp, intervals))
        # Write dummy output of 16000 * 2585 bytes (simulating 2585 sec @ 128k)
        Path(outp).write_bytes(b"cut" + b"\0" * (16000 * 2585 - 3))

    gh = DummyGitHub()
    lib_file = tmp_path / "library.json"
    lib_file.write_text(
        json.dumps({
            "shows": [
                {
                    "id": 514,
                    "name": "Kahe vahel",
                    "episodes": [
                        {
                            "id": 1792141202,
                            "title": "Kahe vahel (16.10.2026)",
                            "duration_seconds": 3600,
                            "url": "https://gh/download/1792141202.mp3",
                        }
                    ],
                }
            ]
        }),
        encoding="utf-8",
    )

    new_duration = recut_episode(
        github=gh,
        show_id=514,
        episode_id=1792141202,
        ad_intervals=[(0, 115), (670, 800), (1450, 1500), (2150, 2270)],
        library_path=lib_file,
        download_func=mock_download,
        remove_ads_func=mock_remove_ads,
    )

    assert len(downloaded) == 1
    assert downloaded[0][0] == "https://gh/download/1792141202.mp3"

    assert len(cuts) == 1
    assert cuts[0][2] == [(0, 115), (670, 800), (1450, 1500), (2150, 2270)]

    assert gh.deleted_assets == [100]
    assert len(gh.uploaded) == 1
    # Vana fail kustutatakse alles siis, kui uus on kohal
    assert gh.events == [("lae", "uus-1792141202.mp3"), ("kustuta", 100), ("nimeta", "1792141202.mp3")]
    assert gh.uploaded[0][3] == "Kahe vahel (16.10.2026)"

    # Verify library updated
    saved_lib = json.loads(lib_file.read_text(encoding="utf-8"))
    ep = saved_lib["shows"][0]["episodes"][0]
    assert ep["duration_seconds"] == 2585
    assert ep["url"] == "https://gh/download/1792141202.mp3"
    assert new_duration == 2585


def test_recut_episode_prefers_raw_asset_if_available(tmp_path):
    downloaded = []

    def mock_download(url, dest):
        downloaded.append((url, dest))
        Path(dest).write_bytes(b"dummy_data_160000_bytes" + b"\0" * 160000)

    cuts = []

    def mock_remove_ads(inp, outp, intervals):
        cuts.append((inp, outp, intervals))
        Path(outp).write_bytes(b"cut" + b"\0" * (16000 * 2500 - 3))

    gh = DummyGitHub()
    # Add raw asset to dummy release
    gh.releases["saade-514"]["assets"].append({
        "id": 101,
        "name": "raw-1792141202.mp3",
        "browser_download_url": "https://gh/download/raw-1792141202.mp3",
        "label": "Kahe vahel (16.10.2026) (Toorsalvestus)",
    })

    lib_file = tmp_path / "library.json"
    lib_file.write_text(
        json.dumps({
            "shows": [
                {
                    "id": 514,
                    "name": "Kahe vahel",
                    "episodes": [
                        {
                            "id": 1792141202,
                            "title": "Kahe vahel (16.10.2026)",
                            "duration_seconds": 2635,
                            "url": "https://gh/download/1792141202.mp3",
                        }
                    ],
                }
            ]
        }),
        encoding="utf-8",
    )

    new_duration = recut_episode(
        github=gh,
        show_id=514,
        episode_id=1792141202,
        ad_intervals=[(0, 100)],
        library_path=lib_file,
        download_func=mock_download,
        remove_ads_func=mock_remove_ads,
    )

    # Should have downloaded the RAW asset
    assert len(downloaded) == 1
    assert downloaded[0][0] == "https://gh/download/raw-1792141202.mp3"

    # Should have deleted the clean asset (id 100), NOT raw asset (id 101)
    assert gh.deleted_assets == [100]

    # Should upload the new clean asset
    assert gh.events[-1] == ("nimeta", "1792141202.mp3")
    assert new_duration == 2500


def _library(tmp_path, *episode_ids):
    lib_file = tmp_path / "library.json"
    lib_file.write_text(json.dumps({"shows": [{"id": 514, "name": "Kahe vahel", "episodes": [
        {"id": i, "title": f"Osa {i}", "duration_seconds": 2800, "url": f"https://gh/download/{i}.mp3"}
        for i in episode_ids]}]}), encoding="utf-8")
    return lib_file


def _durations(lib_file):
    lib = json.loads(lib_file.read_text(encoding="utf-8"))
    return {e["id"]: e["duration_seconds"] for s in lib["shows"] for e in s["episodes"]}


def _download(url, dest):
    Path(dest).write_bytes(url.encode())


def test_upload_failure_keeps_the_old_file(tmp_path):
    gh = DummyGitHub()

    def broken_upload(*args):
        raise OSError("võrk katkes")

    gh.upload_asset = broken_upload
    with pytest.raises(OSError):
        recut_episode(gh, 514, 1792141202, [(0, 100)], _library(tmp_path, 1792141202),
                      download_func=_download, remove_ads_func=lambda i, o, iv: Path(o).write_bytes(b"x"))
    assert gh.deleted_assets == []


def test_auto_recut_without_raw_only_trims_the_end_and_keeps_the_original(tmp_path, monkeypatch):
    monkeypatch.setattr("kuku.recut.detect_outro_cut", lambda path, show_id: 2785.4)
    gh, lib_file, cuts = DummyGitHub(), _library(tmp_path, 1792141202), []

    def cut(inp, outp, intervals):
        cuts.append(intervals)
        Path(outp).write_bytes(b"lyhem")

    assert recut_episode(gh, 514, 1792141202, "auto", lib_file, download_func=_download, remove_ads_func=cut) == 2785
    assert len(cuts) == 1 and len(cuts[0]) == 1
    assert cuts[0][0] == (2785.4, END_OF_FILE)
    assert gh.events == [("lae", "algne-1792141202.mp3"), ("lae", "uus-1792141202.mp3"),
                         ("kustuta", 100), ("nimeta", "1792141202.mp3")]
    assert _durations(lib_file) == {1792141202: 2785}


def test_repeated_end_trim_starts_from_the_kept_original(tmp_path, monkeypatch):
    monkeypatch.setattr("kuku.recut.detect_outro_cut", lambda path, show_id: 2785.4)
    gh = DummyGitHub()
    gh.releases["saade-514"]["assets"].append({
        "id": 102, "name": "algne-1792141202.mp3", "label": "",
        "browser_download_url": "https://gh/download/algne-1792141202.mp3"})
    sources = []
    recut_episode(gh, 514, 1792141202, "auto", _library(tmp_path, 1792141202),
                  download_func=lambda url, dest: (sources.append(url), _download(url, dest)),
                  remove_ads_func=lambda i, o, iv: Path(o).write_bytes(b"lyhem"))
    assert sources == ["https://gh/download/algne-1792141202.mp3"]
    assert gh.events[0] == ("lae", "uus-1792141202.mp3")


def test_auto_recut_without_raw_and_jingle_changes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr("kuku.recut.detect_outro_cut", lambda path, show_id: None)
    gh, lib_file = DummyGitHub(), _library(tmp_path, 1792141202)
    assert recut_episode(gh, 514, 1792141202, "auto", lib_file, download_func=_download) is None
    assert gh.events == []
    assert _durations(lib_file) == {1792141202: 2800}


def test_recut_all_continues_after_a_failed_episode(tmp_path, monkeypatch):
    monkeypatch.setattr("kuku.recut.detect_outro_cut", lambda path, show_id: 2700.0)
    gh, lib_file = DummyGitHub(), _library(tmp_path, 1, 1792141202)  # osa 1 faili pole olemas
    failed = recut_all(gh, lib_file, download_func=_download,
                       remove_ads_func=lambda i, o, iv: Path(o).write_bytes(b"lyhem"))
    assert failed == [1]
    assert _durations(lib_file) == {1: 2800, 1792141202: 2700}
