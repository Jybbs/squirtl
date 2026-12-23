"""
Pins the records a release carries its trained runs through, covering:

- The tar each run packs into, holding its record on the default cartridge
  and its demonstration under `data/runs/`, its episodes, and a checkpoint
  of its weights alone, and the same bytes on a second pack
- The runs a pack refuses before writing any tar, one missing its
  checkpoint or its episodes, one with a line holding no episode, a
  recommended run naming no trained run, and a checkout committing no runs
- The manifest beside the tars, holding the demonstration apart from the
  trained runs and refusing a recommended run it does not list
- A committed search, which packs as a demonstration with no checkpoint
- The release read from GitHub's REST API, its manifest, and the runs it
  fetches, checked against both digests and unpacked whole or not at all,
  the releases listed page by page, and a run retrieved from the release
  attaching it or refused where none does
- The runs a selector matches, and the runs `RunSelection` reads from a
  directory or a release, with the default selection of each command
"""

from collections.abc   import Callable, Mapping
from common.releases   import ADDRESS, GitHub, LISTED
from email.message     import Message
from hashlib           import sha256
from io                import BytesIO
from json              import dumps, loads
from operator          import attrgetter
from pathlib           import Path
from pydantic          import ValidationError
from pytest            import MonkeyPatch, mark, param, raises
from re                import escape
from releases.conftest import Recorder
from tarfile           import open as open_tar
from urllib.error      import HTTPError
from zipfile           import ZipFile

from squirtl.agent.checkpoint import Weights
from squirtl.agent.schemas    import Algorithm
from squirtl.docs.results     import ReleaseSettings
from squirtl.releases.schemas import GithubRelease, PackedRun, ReleaseManifest, RunSelection, Selector
from squirtl.runs.schemas     import Run, Start


def test_a_checkout_committing_no_runs_is_refused_on_its_recommended_run(
    checkout: Callable[[Mapping[str, str]], None]
):
    """
    Asserts that packing a checkout holding no `docs/runs/` under the
    default settings raises `ValueError` naming the recommended run as no
    trained run, leaving no tar written.
    """
    checkout({})

    with raises(ValueError, match="is no trained run"):
        ReleaseManifest.pack()

    assert not ReleaseManifest.folder.exists()


def test_a_directory_selection_reads_each_directory_alone(committed: list[Run]):
    """
    Asserts that a selection of run directories reads each in order, and
    `one` the first, without reading any release.
    """
    selection = RunSelection(
        directories = (committed[2].directory, committed[0].directory)
    )

    assert [run.name for run in selection.every()] == [
        committed[2].name,
        committed[0].name
    ]
    assert selection.one().name == committed[2].name


def test_a_failure_on_a_later_archive_publishes_nothing(
    committed   : list[Run],
    monkeypatch : MonkeyPatch
):
    """
    Asserts that an interruption after the first archive leaves no release.
    """
    pack = PackedRun.pack

    def interrupted(folder: Path, run: Run) -> PackedRun:
        """
        Interrupts the second trained run after the first one has packed.
        """
        if run.name == committed[1].name:
            raise KeyboardInterrupt
        return pack(folder, run)

    monkeypatch.setattr(PackedRun, "pack", interrupted)
    with raises(KeyboardInterrupt):
        ReleaseManifest.pack(ReleaseSettings(recommended_run=committed[0].name))

    assert not ReleaseManifest.folder.exists()
    assert list(ReleaseManifest.folder.parent.iterdir()) == []


def test_a_fetch_refuses_a_local_run_with_other_weights(
    published : GitHub,
    tmp_path  : Path
):
    """
    Asserts that a fetch leaves a different local checkpoint untouched.
    """
    release = GithubRelease.read()
    listing = release.manifest.recommended
    run     = release.fetch(listing, tmp_path)
    Weights(online={}, step=7).save(run.checkpoint)
    with raises(ValueError, match="differs from"):
        release.fetch(listing, tmp_path)
    assert Weights.from_path(run.checkpoint).step == 7


def test_a_fetch_unpacks_the_run_as_it_was_packed(
    committed : list[Run],
    published : GitHub,
    tmp_path  : Path
):
    """
    Asserts that fetching a run into an empty folder unpacks its record, its
    episodes, and its weights, leaving nothing else in the folder, under the
    User-Agent `squirtl` on every request, and that a second fetch downloads
    nothing.
    """
    release = GithubRelease.read()
    run     = release.fetch(release.manifest.recommended, tmp_path / "runs")

    assert (
        run.name, run.directory
    ) == (committed[0].name, tmp_path / "runs" / run.name)
    assert sorted(path.name for path in run.directory.iterdir()) == [
        "checkpoint.npz", "episodes.jsonl", "run.json"
    ]
    assert run.episodes.read_bytes() == committed[0].episodes.read_bytes()
    assert set(published.agents) == {"squirtl"}
    assert [path.name for path in (tmp_path / "runs").iterdir()] == [run.name]

    published.served.clear()

    assert release.fetch(release.manifest.recommended, tmp_path / "runs") == run


def test_a_manifest_recommending_a_run_it_does_not_list_is_refused(
    packed: ReleaseManifest
):
    """
    Asserts that reading a manifest whose `recommended_run` names
    the demonstration rather than one of its trained runs raises a
    `ValidationError` naming it.
    """
    demonstration = packed.demonstrations[0].name

    with raises(ValidationError, match=f"{demonstration} is no trained run"):
        ReleaseManifest.model_validate(
            dict(packed) | {"recommended_run": demonstration}
        )


@mark.parametrize(
    "search",
    [param(False, id="the-demonstration"), param(True, id="a-search")]
)
def test_a_recommended_run_naming_no_trained_run_is_refused_before_any_tar(
    committed : list[Run],
    recorded  : Recorder,
    search    : bool
):
    """
    Asserts that packing under a `recommended_run` naming the demonstration
    or a committed search rather than a trained run raises `ValueError`
    naming it, leaving no tar of any run written.
    """
    name = recorded(5, searches=True).name if search else committed[3].name

    with raises(ValueError, match=f"{name} is no trained run"):
        ReleaseManifest.pack(ReleaseSettings(recommended_run=name))

    assert not ReleaseManifest.folder.exists()


def test_a_release_attaching_no_manifest_is_refused_by_its_tag():
    """
    Asserts that reading the manifest of a release attaching none raises
    `ValueError` naming the release's tag and the manifest's file.
    """
    release = GithubRelease(published_at="2026-11-10T00:00:00Z", tag_name="0.1.0")

    with raises(ValueError, match="The release 0.1.0 attaches no manifest.json"):
        _ = release.manifest


@mark.parametrize(
    "missing",
    [
        param(attrgetter("checkpoint"), id="the-checkpoint"),
        param(attrgetter("episodes"),   id="the-episodes")
    ]
)
def test_a_run_missing_its_checkpoint_or_its_episodes_is_refused_before_any_tar(
    committed : list[Run],
    missing   : Callable[[Run], Path]
):
    """
    Asserts that a pack raises `FileNotFoundError` naming the directory of
    the trained run packed last and the file it lacks, where its checkpoint
    or its episodes are gone, leaving no tar of any run written.
    """
    run = committed[2]
    missing(run).unlink()

    with raises(
        FileNotFoundError,
        match = escape(f"{run.directory} holds no {missing(run).name}")
    ):
        ReleaseManifest.pack(ReleaseSettings(recommended_run=committed[0].name))

    assert not ReleaseManifest.folder.exists()


@mark.parametrize(
    "stale",
    [param(2, id="a-trained-run-packed-last"), param(3, id="the-demonstration")]
)
def test_a_run_with_a_line_holding_no_episode_is_refused_before_any_tar(
    committed : list[Run],
    stale     : int
):
    """
    Asserts that a pack raises `ValueError` naming the episodes and the
    line of a run whose episode records a share under a name since retired,
    leaving no tar of any run written.
    """
    run = committed[stale]
    run.episodes.write_text(
        run.episodes.read_text(encoding="utf-8").replace('"goal"', '"starter"'),
        encoding = "utf-8"
    )

    with raises(ValueError, match=escape(f"Line 1 of {run.episodes} holds no episode")):
        ReleaseManifest.pack(ReleaseSettings(recommended_run=committed[0].name))

    assert not ReleaseManifest.folder.exists()


def test_a_release_with_no_selector_matches_every_packed_run(
    packed    : ReleaseManifest,
    published : GitHub
):
    """
    Asserts that a release matches every run a tar holds, the trained runs
    and then the demonstration, where no selector names any.
    """
    assert GithubRelease.read().matched(None) == packed.packed


@mark.parametrize(
    ("tag", "address"),
    [
        param(None,    f"{ADDRESS}/latest",      id="the-latest"),
        param("0.2.0", f"{ADDRESS}/tags/0.2.0", id="a-tag")
    ]
)
def test_a_release_reads_from_the_address_its_tag_gives(
    address   : str,
    published : GitHub,
    tag       : str | None
):
    """
    Asserts that reading a release asks the REST API's address for the tag,
    or for the latest release without one, under the User-Agent `squirtl`.
    """
    published.served[address] = dumps(
        {"published_at": "2026-11-10T00:00:00Z", "tag_name": "read"}
    ).encode()

    assert GithubRelease.read(tag).tag == "read"
    assert published.agents == ["squirtl"]


@mark.parametrize(
    ("tag", "message"),
    [
        param("9.9.9", "Jybbs/squirtl publishes no release 9.9.9$", id="a-tag"),
        param(None,    "Jybbs/squirtl publishes no release$",       id="the-latest")
    ]
)
def test_a_release_github_does_not_publish_is_refused(
    github  : GitHub,
    message : str,
    tag     : str | None
):
    """
    Asserts that reading a release GitHub answers with 404 raises
    `ValueError` naming the repository, and the tag where one is given.
    """
    with raises(ValueError, match=message):
        GithubRelease.read(tag)


def test_a_retrieval_fetches_the_run_from_the_release_attaching_it(
    committed : list[Run],
    published : GitHub,
    tmp_path  : Path
):
    """
    Asserts that retrieving the demonstration `docs/runs/` leaves out
    fetches it from the release whose tar holds it, its episodes as packed,
    and that a second retrieval reads the folder alone, requesting nothing.
    """
    demonstration = committed[3]
    run           = GithubRelease.retrieve(demonstration.name, tmp_path / "runs")

    assert run.directory == tmp_path / "runs" / demonstration.name
    assert run.episodes.read_bytes() == demonstration.episodes.read_bytes()

    published.served.clear()

    assert GithubRelease.retrieve(demonstration.name, tmp_path / "runs") == run


def test_a_retrieval_passes_over_a_release_attaching_no_tar_of_the_run(
    committed : list[Run],
    published : GitHub,
    tmp_path  : Path
):
    """
    Asserts that a retrieval passes over a release listed first that
    attaches neither a tar of the run nor a manifest, without reading that
    release's manifest, and fetches the run from the next release.
    """
    published.releases.insert(
        0,
        {"published_at": "2026-10-02T00:00:00Z", "tag_name": "0.1.0", "assets": []}
    )
    published.served[LISTED] = dumps(published.releases).encode()

    assert GithubRelease.retrieve(committed[3].name, tmp_path / "runs").name == (
        committed[3].name
    )


def test_a_run_with_non_default_curriculum_settings_is_left_out_of_the_manifest(
    committed : list[Run],
    recorded  : Recorder
):
    """
    Asserts that a committed run trained under non-default curriculum
    settings, such as held windows, stays out of the release manifest so it
    does not collide with the default curriculum run for the same seed, and
    that a pack reads no directory of it under `data/runs/`.
    """
    held = recorded(4, demonstration=committed[3].name, seed=1)
    Path("docs/runs", held.name, Run.file).write_text(
        held.model_copy(
            update = {
                "settings": held.settings.model_copy(
                    update = {
                        "curriculum": held.settings.curriculum.model_copy(
                            update = {"forward": (0.01, 0.01)}
                        )
                    }
                )
            }
        ).model_dump_json(indent=2),
        encoding = "utf-8"
    )
    held.directory.rename("data/held")

    manifest = ReleaseManifest.pack(ReleaseSettings(recommended_run=committed[0].name))

    assert [run.name for run in manifest.runs] == [run.name for run in committed[:3]]


@mark.parametrize(
    ("asset_digest", "manifest_digest"),
    [
        param("sha256:0", None, id="the-assets-digest"),
        param(None,       "0",  id="the-manifests-digest")
    ]
)
def test_a_tar_differing_from_either_digest_is_refused_leaving_no_run(
    asset_digest    : str | None,
    manifest_digest : str | None,
    published       : GitHub,
    tmp_path        : Path
):
    """
    Asserts that a tar whose digest differs from the one its asset carries,
    or, where GitHub carries none, from the one the manifest records, is
    refused naming the run, leaving nothing in the folder.
    """
    release = GithubRelease.read()
    listing = release.manifest.recommended
    damaged = release.model_copy(
        update = {
            "assets": tuple(
                asset.model_copy(update={"digest": asset_digest})
                if asset.name == listing.asset else asset
                for asset in release.assets
            )
        }
    )

    with raises(ValueError, match=listing.name):
        damaged.fetch(
            listing.model_copy(update={"sha256": manifest_digest or listing.sha256}),
            tmp_path / "runs"
        )

    assert list((tmp_path / "runs").iterdir()) == []


def test_a_search_packs_as_a_demonstration_holding_no_checkpoint(
    committed : list[Run],
    recorded  : Recorder
):
    """
    Asserts that a search `docs/runs/` lists packs among the demonstrations
    rather than the trained runs, its tar holding its record and its
    episodes as written and no checkpoint.
    """
    search   = recorded(5, searches=True)
    manifest = ReleaseManifest.pack(ReleaseSettings(recommended_run=committed[0].name))
    packed   = next(run for run in manifest.demonstrations if run.name == search.name)

    with open_tar(ReleaseManifest.folder / packed.asset, "r:zst") as archive:
        members = {
            Path(name).name: archive.extractfile(name).read()
            for name in archive.getnames()
        }

    assert [run.name for run in manifest.runs] == [run.name for run in committed[:3]]
    assert [run.name for run in manifest.demonstrations] == sorted(
        (search.name, committed[3].name)
    )
    assert sorted(members) == ["episodes.jsonl", "run.json"]
    assert loads(members["run.json"])["searches"] is True
    assert members["episodes.jsonl"] == search.episodes.read_bytes()


def test_a_search_with_non_default_curriculum_settings_still_packs(
    committed : list[Run],
    recorded  : Recorder
):
    """
    Asserts that a listed search recording non-default curriculum settings,
    as `squirtl shorten` copies them from a run that held its windows, packs
    among the demonstrations.
    """
    search = recorded(5, searches=True)
    Path("docs/runs", search.name, Run.file).write_text(
        search.model_copy(
            update = {
                "settings": search.settings.model_copy(
                    update = {
                        "curriculum": search.settings.curriculum.model_copy(
                            update = {"forward": (0.01, 0.01)}
                        )
                    }
                )
            }
        ).model_dump_json(indent=2),
        encoding = "utf-8"
    )

    manifest = ReleaseManifest.pack(ReleaseSettings(recommended_run=committed[0].name))

    assert search.name in {run.name for run in manifest.demonstrations}


@mark.parametrize(
    ("selector", "matched"),
    [
        param(Selector(),                          [0, 1, 2], id="nothing-set"),
        param(Selector(agent=Algorithm.PPO),       [0, 1],    id="the-agent"),
        param(Selector(start=Start.CURRICULUM),    [1],       id="the-start"),
        param(Selector(agent="ppo", seed=2),       [],        id="no-run")
    ]
)
def test_a_selector_matches_each_run_holding_every_setting_it_sets(
    matched  : list[int],
    packed   : ReleaseManifest,
    selector : Selector
):
    """
    Asserts that a selector matches the trained runs holding every setting
    it sets, and every run where it sets none.
    """
    assert [run for run in packed.runs if selector.matches(run)] == [
        packed.runs[index] for index in matched
    ]


@mark.parametrize(
    "fields",
    [
        param({},                                            id="neither"),
        param({"directories": (Path("x"),), "release": "0.2.0"}, id="both"),
        param(
            {"directories": (Path("x"),), "selector": Selector(seed=1)},
            id = "a-selector-beside-a-directory"
        )
    ]
)
def test_a_selection_names_a_directory_or_a_release_alone(fields: dict[str, object]):
    """
    Asserts that a selection naming neither source, both, or a selector
    beside run directories is refused.
    """
    with raises(ValidationError):
        RunSelection(**fields)


@mark.parametrize(
    ("selector", "every", "one"),
    [
        param(None,                  [0, 3],    3,    id="the-default"),
        param(Selector(seed=2),      [2],       2,    id="one-match"),
        param(Selector(agent="ppo"), [0, 1, 3], None, id="three-matches")
    ]
)
def test_a_release_selection_reads_the_runs_each_command_plays(
    committed : list[Run],
    every     : list[int],
    github    : GitHub,
    one       : int | None,
    recorded  : Recorder,
    selector  : Selector | None
):
    """
    Asserts that `every` reads each seed of the recommended run's agent
    and start with no selector and every match otherwise, and that `one`
    reads the recommended run with no selector and the selector's one match
    otherwise, refusing several matches by naming each, every run fetched
    into `Run.folder` once the runs packed there are moved away.
    """
    trained = [*committed[:3], recorded(4, seed=3)]
    github.publish(
        ReleaseManifest.pack(ReleaseSettings(recommended_run=trained[3].name))
    )
    Run.folder.rename("data/packed")
    selection = RunSelection(release="0.2.0", selector=selector)

    assert [(run.name, run.directory) for run in selection.every()] == [
        (trained[index].name, Run.folder / trained[index].name) for index in every
    ]

    if one is None:
        with raises(
            ValueError,
            match = ", ".join(trained[index].name for index in every)
        ):
            selection.one()
    else:
        assert selection.one().name == trained[one].name


def test_a_second_pack_writes_the_same_bytes(packed: ReleaseManifest):
    """
    Asserts that packing the same runs again writes each tar and the
    manifest byte for byte as the first pack did.
    """
    first = {path: path.read_bytes() for path in packed.files}
    ReleaseManifest.pack(ReleaseSettings(recommended_run=packed.recommended_run))

    assert {path: path.read_bytes() for path in packed.files} == first


def test_a_selection_matching_no_run_is_refused_by_the_tag(published: GitHub):
    """
    Asserts that a selector matching none of a release's runs raises
    `ValueError` naming the release's tag.
    """
    with raises(ValueError, match="No run of the release 0.2.0 matches"):
        RunSelection(release="0.2.0", selector=Selector(seed=5)).every()


def test_a_tar_holds_the_record_the_episodes_and_the_weights_alone(
    committed : list[Run],
    packed    : ReleaseManifest
):
    """
    Asserts that the tar of a run following a demonstration holds its
    folder's record, naming the default cartridge and the demonstration
    under `data/runs/`, its episodes as written, and a checkpoint holding
    `agent.pt` alone, whose weights read back as the run's, each member
    under a header naming no owner, dated at the epoch, and set to mode
    `0o644` whatever mode its file held.
    """
    run = committed[1]
    run.episodes.chmod(0o600)
    ReleaseManifest.pack(ReleaseSettings(recommended_run=packed.recommended_run))

    with open_tar(ReleaseManifest.folder / packed.runs[1].asset, "r:zst") as archive:
        members = {
            Path(name).name: archive.extractfile(name).read()
            for name in archive.getnames()
            if name.startswith(f"{run.name}/")
        }
        headers = {
            (entry.gid, entry.gname, entry.mode, entry.mtime, entry.uid, entry.uname)
            for entry in archive.getmembers()
        }

    record = loads(members["run.json"])["settings"]
    (ReleaseManifest.folder / "checkpoint.npz").write_bytes(members["checkpoint.npz"])

    assert sorted(members) == ["checkpoint.npz", "episodes.jsonl", "run.json"]
    assert headers == {(0, "", 0o644, 0, 0, "")}
    assert (record["emulator"]["cartridge"], record["curriculum"]["demonstration"]) == (
        "data/rom.gb",
        f"data/runs/{committed[3].name}"
    )
    assert members["episodes.jsonl"] == run.episodes.read_bytes()
    assert ZipFile(ReleaseManifest.folder / "checkpoint.npz").namelist() == ["agent.pt"]
    assert [
        (weights.online["weight"].tolist(), weights.step)
        for weights in map(
            Weights.from_path,
            (ReleaseManifest.folder / "checkpoint.npz", run.checkpoint)
        )
    ] == [([1.0, 2.0], 8)] * 2


def test_a_tar_reaching_outside_its_folder_is_refused(
    published : GitHub,
    tmp_path  : Path
):
    """
    Asserts that a tar holding a member whose path leaves the folder
    it unpacks into, which `tarfile`'s `data` filter refuses, raises
    `ValueError`, leaving no directory behind.
    """
    release = GithubRelease.read()
    listing = release.manifest.recommended
    escape  = tmp_path / "escape.tar.zst"

    with open_tar(escape, "w:zst") as archive:
        archive.add(Run.folder / listing.name / "run.json", "../outside.json")

    asset = release.attached(listing.asset)
    published.served[asset.url] = escape.read_bytes()
    digest  = sha256(published.served[asset.url]).hexdigest()
    escaped = release.model_copy(
        update = {
            "assets": tuple(
                attached.model_copy(update={"digest": f"sha256:{digest}"})
                if attached is asset else attached
                for attached in release.assets
            )
        }
    )

    with raises(ValueError, match="does not unpack"):
        escaped.fetch(listing.model_copy(update={"sha256": digest}), tmp_path / "runs")

    assert list((tmp_path / "runs").iterdir()) == []


def test_a_tar_whose_asset_carries_no_digest_is_checked_against_the_manifest(
    published : GitHub,
    tmp_path  : Path
):
    """
    Asserts that a tar whose asset carries no digest, as GitHub leaves an
    asset it computed none for, unpacks once it matches the manifest's.
    """
    release = GithubRelease.read()
    listing = release.manifest.recommended
    bare    = release.model_copy(
        update = {
            "assets": tuple(
                asset.model_copy(update={"digest": None}) for asset in release.assets
            )
        }
    )

    assert bare.fetch(listing, tmp_path / "runs").name == listing.name


def test_an_empty_search_cannot_supply_a_release_demonstration(
    committed : list[Run],
    recorded  : Recorder
):
    """
    Asserts that a search without an episode cannot supply a demonstration.
    """
    recorded(5, searches=True).episodes.write_bytes(b"")
    with raises(ValueError, match="holds no demonstration"):
        ReleaseManifest.pack(ReleaseSettings(recommended_run=committed[0].name))

    assert not ReleaseManifest.folder.exists()


@mark.usefixtures("published")
def test_a_retrieval_no_published_release_attaches_is_refused_naming_the_run(
    tmp_path: Path
):
    """
    Asserts that retrieving a run no release's assets hold is refused,
    naming the run, and leaves no folder behind.
    """
    with raises(ValueError, match="No published release attaches the run 20261108T"):
        GithubRelease.retrieve("20261108T000042.000000Z", tmp_path / "runs")

    assert not (tmp_path / "runs").exists()


def test_an_error_listing_the_releases_is_raised_as_it_came(github: GitHub):
    """
    Asserts that an error GitHub answers the listing of releases with is
    raised as the `HTTPError` it came as, rather than read as no release.
    """
    github.served.clear()

    with raises(HTTPError, match="404"):
        list(GithubRelease.listed())


@mark.parametrize("fault", ["truncated", "empty", "length", "duplicate"])
def test_a_release_refuses_an_incomplete_or_duplicate_search_episode(
    committed : list[Run],
    fault     : str,
    recorded  : Recorder
):
    """
    Asserts that a search supplies exactly one complete winning recording.
    """
    search = recorded(5, searches=True)
    winner = search.episode()
    if fault == "duplicate":
        search.append(search.episodes, winner)
    else:
        search.episodes.write_bytes(b"")
        if fault == "empty":
            empty  = winner.recording.model_copy(update={"presses": b""})
            winner = winner.model_copy(update={"recording": empty})
        elif fault == "length":
            winner = winner.model_copy(update={"length": 20})
        else:
            winner = winner.model_copy(update={"terminated": False})

        search.append(search.episodes, winner)

    with raises(ValueError, match="search winner"):
        ReleaseManifest.pack(ReleaseSettings(recommended_run=committed[0].name))
    assert not ReleaseManifest.folder.exists()


def test_an_existing_release_must_hold_its_own_archives(packed: ReleaseManifest):
    """
    Asserts that a link to an archive outside the release stays untouched,
    even when the linked file holds the expected bytes.
    """
    first = packed.files[0]
    moved = first.rename(first.parent.parent / first.name).absolute()
    first.symlink_to(moved)
    with raises(ValueError, match="verified release"):
        ReleaseManifest.pack(ReleaseSettings(recommended_run=packed.recommended_run))

    assert first.readlink() == moved


def test_an_incomplete_existing_release_is_left_untouched(packed: ReleaseManifest):
    """
    Asserts that packing refuses a partial release and keeps its bytes.
    """
    first = packed.files[0]
    first.write_bytes(b"unfinished")
    with raises(ValueError, match="verified release"):
        ReleaseManifest.pack(ReleaseSettings(recommended_run=packed.recommended_run))
    assert first.read_bytes() == b"unfinished"


def test_another_error_from_github_is_raised_as_it_came(monkeypatch: MonkeyPatch):
    """
    Asserts that an error GitHub answers with other than 404 reaches the
    caller as the `HTTPError` it raised.
    """

    def refused(request: object):
        """
        Answers every request with GitHub's 403.
        """
        raise HTTPError(ADDRESS, 403, "Forbidden", Message(), BytesIO())

    monkeypatch.setattr("squirtl.releases.schemas.urlopen", refused)

    with raises(HTTPError):
        GithubRelease.read()


def test_the_manifest_lists_the_demonstration_apart_with_each_digest(
    committed : list[Run],
    packed    : ReleaseManifest
):
    """
    Asserts that the manifest lists the three trained runs and, apart from
    them, the demonstration, each beside the settings it recorded and the
    digest of its tar, and reads back from `manifest.json` as written.
    """
    assert [(run.name, run.agent, run.start, run.seed) for run in packed.runs] == [
        (committed[0].name, Algorithm.PPO, Start.BEDROOM,    1),
        (committed[1].name, Algorithm.PPO, Start.CURRICULUM, 1),
        (committed[2].name, Algorithm.DQN, Start.BEDROOM,    2)
    ]
    assert [run.name for run in packed.demonstrations] == [committed[3].name]
    assert all(
        sha256(
            (ReleaseManifest.folder / run.asset).read_bytes()
        ).hexdigest() == run.sha256
        for run in packed.packed
    )
    assert ReleaseManifest.model_validate_json(
        (ReleaseManifest.folder / ReleaseManifest.file).read_bytes()
    ) == packed


@mark.parametrize("file", ["episodes.jsonl", "checkpoint.npz", "run.json"])
def test_a_fetch_refuses_incomplete_existing_runs_without_replacing_them(
    file      : str,
    published : GitHub,
    tmp_path  : Path
):
    """
    Asserts that a fetch neither fills a missing file nor replaces a link to
    a copy of that file.
    """
    release = GithubRelease.read()
    listing = release.manifest.recommended
    path    = release.fetch(listing, tmp_path).directory / file
    moved   = path.rename(tmp_path / file)
    with raises(FileNotFoundError):
        release.fetch(listing, tmp_path)
    assert not path.exists()

    path.symlink_to(moved)
    with raises(ValueError, match="links to"):
        release.fetch(listing, tmp_path)
    assert path.readlink() == moved


def test_the_releases_listed_run_on_to_the_next_page_after_a_full_one(github: GitHub):
    """
    Asserts that the releases read past a full first page of 100 to the
    second page, and stop at that page, which comes back short.
    """
    release = {
        "published_at" : "2026-11-10T00:00:00Z",
        "tag_name"     : "0.1.0",
        "assets"       : []
    }
    github.served[LISTED] = dumps([release] * 100).encode()
    github.served[f"{ADDRESS}?per_page=100&page=2"] = dumps([release]).encode()

    assert len(list(GithubRelease.listed())) == 101
