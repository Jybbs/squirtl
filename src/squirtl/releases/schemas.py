"""
Defines the records a release of *SquiRtL* carries its trained runs through:

- `PackedRun`, one run `squirtl pack` writes as a Zstandard tar, and
  `ReleaseManifest`, the listing of every such tar under the
  `ReleaseSettings` the pack read
- `GithubRelease` and `GithubAsset`, a release GitHub publishes and each
  file attached to it, from which `squirtl fetch` unpacks the runs and
  `squirtl train` the demonstration a run `docs/runs/` commits
- `Selector` and `RunSelection`, the runs `squirtl watch` and `squirtl
  evaluate` read from a run directory or from a release

It also defines `requested`, which builds a request GitHub's REST API
accepts.
"""

from collections.abc import Iterator
from filecmp         import cmp
from functools       import cached_property
from hashlib         import file_digest, sha256
from http            import HTTPStatus
from itertools       import count
from pathlib         import Path
from pydantic        import AwareDatetime, Field, NonNegativeInt, TypeAdapter, model_validator
from rich.console    import Console
from rich.progress   import wrap_file
from shutil          import copyfileobj
from tarfile         import TarError, TarInfo, open as open_tar
from tempfile        import TemporaryDirectory
from typing          import ClassVar, Self
from urllib.error    import HTTPError
from urllib.parse    import urlparse
from urllib.request  import Request, urlopen

from squirtl.agent.checkpoint import Weights
from squirtl.agent.schemas    import Algorithm
from squirtl.docs.results     import (
    ReleaseSettings, Results, addresses, default_curriculum
)
from squirtl.emulator.schemas import EmulatorSettings, Record
from squirtl.runs.schemas     import Run, RunListing, Start


def checked(directory: Path, name: str) -> Run:
    """
    Checks a run before packing, publishing or reusing its directory. A
    release contains whole episodes and a readable trained network.
    """
    if directory.is_symlink() or (directory / Run.file).is_symlink():
        raise ValueError(f"{directory} links to a run or its record")

    run = Run.read(directory)
    if run.name != name:
        raise ValueError(f"{directory} does not hold the expected run {name}")

    run.check_files()
    if run.episodes.is_symlink() or (not run.searches and run.checkpoint.is_symlink()):
        raise ValueError(f"{directory} links to its episodes or checkpoint")

    with run.episodes.open("rb") as episodes:
        if episodes.seek(0, 2):
            episodes.seek(-1, 2)
            if episodes.read() != b"\n":
                raise ValueError(f"{run.episodes} ends in an unfinished episode")

    if run.searches:
        if run.search_winner is None:
            raise ValueError(f"{run.episodes} holds no demonstration")
    else:
        run.check_episodes()
        Weights.from_path(run.checkpoint)

    return run


def requested(url: str) -> Request:
    """
    Builds a request for `url` carrying the User-Agent GitHub's REST API
    requires of every call and the media type its documentation recommends.
    """
    return Request(
        url,
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "squirtl"}
    )


class GithubAsset(Record, extra="ignore"):
    """
    One file a GitHub release attaches, under the fields GitHub's REST API
    names.
    """

    name: str
    """
    The file's name.
    """

    size: NonNegativeInt
    """
    The file's length in bytes.
    """

    digest: str | None = None
    """
    The digest GitHub computed for the file, as `sha256:<hex>`, or `None`
    for a file it carries none for.
    """

    url: str = Field(alias="browser_download_url")
    """
    The address the file downloads from with no login.
    """

    def download(self, path: Path) -> str:
        """
        Writes the file to `path` behind a progress bar on standard error
        bearing its name.

        Returns:
            The SHA-256 digest of what was written, in hexadecimal.
        """
        with (
            urlopen(requested(self.url)) as response,
            wrap_file(
                response,
                self.size,
                console     = Console(stderr=True),
                description = self.name
            ) as source,
            path.open("wb") as file
        ):
            copyfileobj(source, file)

        with path.open("rb") as file:
            return file_digest(file, "sha256").hexdigest()


def normalized(entry: TarInfo) -> TarInfo:
    """
    Clears the owner and the time of a tar's `entry` and sets its mode, so
    the same file always writes the same header.
    """
    return entry.replace(
        deep  = False,
        gid   = 0,
        gname = "",
        mode  = 0o644,
        mtime = 0,
        uid   = 0,
        uname = ""
    )


class PackedRun(RunListing):
    """
    One run as `squirtl pack` writes it, a Zstandard tar holding its
    `run.json`, its episodes, and, for a run that trained an agent, a
    checkpoint of its `Weights` alone, all inside a folder bearing its name.
    """

    suffix: ClassVar[str] = ".tar.zst"

    sha256: str
    """
    The SHA-256 digest of the tar, in hexadecimal.
    """

    @property
    def asset(self) -> str:
        """
        Names the tar's file, the name of the asset a release attaches it
        under.
        """
        return self.name + self.suffix

    @classmethod
    def pack(cls, folder: Path, run: Run) -> Self:
        """
        Writes `run` into `folder` as the tar `asset` names, its record
        naming the cartridge `EmulatorSettings` defaults to and any
        demonstration by its name under `Run.folder`, and the checkpoint of
        a run that trained an agent holding its `Weights` with no optimizer
        state and no replay memory, whereas a search packs no checkpoint.
        Each member's header is `normalized`, so a run whose files are
        unchanged writes the same bytes.
        """
        demonstration = run.settings.curriculum.demonstration
        settings      = run.settings.following(
            demonstration and Run.folder / demonstration.name
        ).model_copy(
            update = {
                "emulator": run.settings.emulator.model_copy(
                    update = {"cartridge": EmulatorSettings().cartridge}
                )
            }
        )
        tar = folder / (run.name + cls.suffix)

        with TemporaryDirectory() as staging:
            record = Path(staging, Run.file)
            record.write_text(
                run.model_copy(update={"settings": settings}).model_dump_json(indent=2),
                encoding = "utf-8"
            )
            staged = [record]

            if not run.searches:
                staged.append(checkpoint := Path(staging, "checkpoint.npz"))
                Weights.from_path(run.checkpoint).save(checkpoint)

            with open_tar(tar, "w:zst") as archive:
                for path in (*staged, run.episodes):
                    archive.add(path, f"{run.name}/{path.name}", filter=normalized)

        with tar.open("rb") as file:
            return cls.of(run, sha256=file_digest(file, "sha256").hexdigest())

    def unpack(self, folder: Path, tar: Path) -> Run:
        """
        Verifies the digest and extracts only the run's regular files into a
        private directory. Checks each before publication.
        """
        with tar.open("rb") as file:
            if file_digest(file, "sha256").hexdigest() != self.sha256:
                raise ValueError(f"{tar} differs from its manifest")

        try:
            with open_tar(tar, "r:zst") as archive:
                allowed = {f"{self.name}/{name}" for name in (
                    Run.file, "episodes.jsonl", "checkpoint.npz"
                )}
                for entry in archive:
                    if not entry.isfile() or entry.name not in allowed:
                        raise ValueError(f"{tar} does not unpack as {self.name}")
                    allowed.remove(entry.name)
                    archive.extract(entry, folder, filter="data")
        except TarError as error:
            raise ValueError(f"{tar} does not unpack, since {error}") from error

        return self.verified(folder / self.name)

    def verified(self, directory: Path) -> Run:
        """
        Checks the directory's identity against the release listing.
        """
        run = checked(directory, self.name)
        if type(self).of(run, sha256=self.sha256) != self:
            raise ValueError(f"{directory} differs from the listing for {self.name}")

        return run


class ReleaseManifest(ReleaseSettings):
    """
    The listing of every tar a release carries, written as `file` beside
    them, the trained runs `docs/runs/` commits at the default curriculum
    settings apart from each demonstration, meaning each search it commits
    and each run their curriculum follows, so no selection of the trained
    runs matches a demonstration.
    """

    file   : ClassVar[str]  = "manifest.json"
    folder : ClassVar[Path] = Path("dist/runs")

    demonstrations: tuple[PackedRun, ...]
    """
    Each search `docs/runs/` commits and each run a trained run follows, in
    the order of its name.
    """

    runs: tuple[PackedRun, ...]
    """
    Each trained run, in the order of its name.
    """

    @property
    def files(self) -> tuple[Path, ...]:
        """
        Locates each tar the manifest lists and then the manifest itself,
        each under `folder`.
        """
        return (
            *(self.folder / run.asset for run in self.packed),
            self.folder / self.file
        )

    @property
    def packed(self) -> tuple[PackedRun, ...]:
        """
        Lists every run a tar holds, the trained runs and then each
        demonstration.
        """
        return self.runs + self.demonstrations

    @property
    def recommended(self) -> PackedRun:
        """
        Finds the trained run `recommended_run` names.
        """
        return next(run for run in self.runs if run.name == self.recommended_run)

    @classmethod
    def pack(cls, settings: ReleaseSettings = ReleaseSettings()) -> Self:
        """
        Packs each run `Results.directories` lists that trained an agent
        under the default curriculum settings, then each demonstration,
        meaning each search it lists and each run the trained runs
        follow, from its directory under `Run.folder` by its name, into
        `folder`, and writes the manifest listing them there as `file`.
        The record each listed directory holds says which runs those
        are, so a run left out needs no directory under `Run.folder`.
        Before writing any tar, it checks the recommended run through
        `ReleaseSettings.check_recommends`, then each run's files
        through `Run.check_files` and every line of its episodes through
        `Run.check_episodes`.

        Raises:
            FileNotFoundError: Where a listed directory or a run's holds
                               no record, a run's holds no episodes, or a
                               trained run's holds no checkpoint.
            ValueError: Where `settings` recommends none of the trained
                        runs, or a line of a run's episodes holds no
                        `Episode`.
        """
        committed = [
            checked(Run.folder / directory.name, directory.name)
            for directory in Results.directories()
            if (record := Run.read(directory)).searches
            or default_curriculum(record.settings.curriculum)
        ]
        trained = [run for run in committed if not run.searches]
        settings.check_recommends({run.name for run in trained})
        followed = sorted(
            {run.name for run in committed if run.searches}
            | {
                demonstration.name
                for run in trained
                if (demonstration := run.settings.curriculum.demonstration)
            }
        )
        demonstrations = [checked(Run.folder / name, name) for name in followed]

        cls.folder.parent.mkdir(exist_ok=True, parents=True)
        with TemporaryDirectory(dir=cls.folder.parent) as staging:
            folder   = Path(staging)
            manifest = cls(
                **dict(settings),
                demonstrations = tuple(
                    PackedRun.pack(folder, run) for run in demonstrations
                ),
                runs = tuple(PackedRun.pack(folder, run) for run in trained)
            )
            for listing in manifest.packed:
                with TemporaryDirectory(dir=folder) as unpacked:
                    listing.unpack(Path(unpacked), folder / listing.asset)

            (folder / cls.file).write_text(
                manifest.model_dump_json(indent=2),
                encoding = "utf-8"
            )

            if cls.folder.exists() or cls.folder.is_symlink():
                if (
                    cls.folder.is_symlink()
                    or set(cls.folder.iterdir()) != set(manifest.files)
                    or any(
                        path.is_symlink()
                        or not cmp(path, folder / path.name, shallow=False)
                        for path in manifest.files
                    )
                ):
                    raise ValueError(f"{cls.folder} differs from the verified release")
            else:
                folder.rename(cls.folder)

        return manifest

    @model_validator(mode="after")
    def recommends_a_run(self) -> Self:
        """
        Refuses a `recommended_run` naming none of the trained runs.

        Raises:
            ValueError: Where no trained run bears that name.
        """
        self.check_recommends({run.name for run in self.runs})

        return self


class GithubRelease(Record, extra="ignore"):
    """
    One release a GitHub repository publishes, under the fields GitHub's
    REST API names.
    """

    assets: tuple[GithubAsset, ...] = ()
    """
    Each file the release attaches.
    """

    published: AwareDatetime = Field(alias="published_at")
    """
    When the release was published.
    """

    tag: str = Field(alias="tag_name")
    """
    The tag the release names.
    """

    @cached_property
    def manifest(self) -> ReleaseManifest:
        """
        Downloads the manifest the release attaches.

        Raises:
            ValueError: Where the release attaches no manifest.
        """
        asset = self.attached(ReleaseManifest.file)
        with urlopen(requested(asset.url)) as response:
            body = response.read()

        if len(body) != asset.size or asset.digest not in {
            None,
            f"sha256:{sha256(body).hexdigest()}"
        }:
            raise ValueError(f"The manifest of {self.tag} differs from its asset")

        return ReleaseManifest.model_validate_json(body)

    def attached(self, name: str) -> GithubAsset:
        """
        Finds the file the release attaches under `name`.

        Raises:
            ValueError: Where it attaches none, naming the release's tag.
        """
        if asset := next((asset for asset in self.assets if asset.name == name), None):
            return asset

        raise ValueError(f"The release {self.tag} attaches no {name}")

    def fetch(self, run: PackedRun, folder: Path = Run.folder) -> Run:
        """
        Downloads the tar of `run` through its asset's `download`, checks
        it against the digest its asset carries and the one the manifest
        records, and unpacks it through `tarfile`'s `data` filter into a
        temporary directory inside `folder`, which then takes the run's name
        there. A run `folder` already holds downloads nothing.

        Returns:
            The run, read from its directory inside `folder`.

        Raises:
            ValueError: Where the release attaches no tar for the run,
                        the tar's digest differs from either, or `tarfile`
                        refuses to unpack the tar.
        """
        if Path(run.name).name != run.name or run.name in {"", ".."}:
            raise ValueError(f"Invalid run name {run.name}")

        directory = folder / run.name
        if directory.exists() or directory.is_symlink():
            existing = run.verified(directory)
            with TemporaryDirectory() as staging:
                if PackedRun.pack(Path(staging), existing) != run:
                    raise ValueError(f"{directory} differs from the release {self.tag}")

            return existing

        asset = self.attached(run.asset)
        folder.mkdir(exist_ok=True, parents=True)

        with TemporaryDirectory(dir=folder, prefix=".") as staging:
            tar    = Path(staging, asset.name)
            digest = asset.download(tar)

            if digest != run.sha256 or asset.digest not in {None, f"sha256:{digest}"}:
                raise ValueError(
                    f"The tar of {run.name} in the release {self.tag} has the "
                    f"SHA-256 digest {digest}, where its asset carries "
                    f"{asset.digest} and the manifest records {run.sha256}"
                )

            run.unpack(Path(staging), tar).directory.rename(directory)

        return run.verified(directory)

    @classmethod
    def listed(cls) -> Iterator[Self]:
        """
        Reads each release of *SquiRtL*'s repository GitHub publishes, in
        the order its REST API lists them, a page of 100 at a time, the most
        a page holds, until a page comes back short.

        Raises:
            HTTPError: Where GitHub answers with an error, its response
                       closed.
        """
        size, pages = 100, TypeAdapter(list[cls])

        for page in count(1):
            try:
                with urlopen(
                    requested(f"{cls.releases()}?per_page={size}&page={page}")
                ) as response:
                    releases = pages.validate_json(response.read())
            except HTTPError as error:
                error.close()
                raise

            yield from releases

            if len(releases) < size:
                return

    def matched(self, selector: Selector | None) -> tuple[PackedRun, ...]:
        """
        Lists the trained runs the release's manifest lists that `selector`
        matches, or every run a tar holds where `selector` is `None`.

        Raises:
            ValueError: Where none does, naming the release's tag.
        """
        if selector is None:
            return self.manifest.packed

        if matches := tuple(filter(selector.matches, self.manifest.runs)):
            return matches

        raise ValueError(f"No run of the release {self.tag} matches the selection")

    @classmethod
    def read(cls, tag: str | None = None) -> Self:
        """
        Reads the release of *SquiRtL*'s repository that `tag` names, or its
        latest release where `tag` is `None`, over GitHub's REST API with
        no login.

        Raises:
            HTTPError: Where GitHub answers with an error other than 404.
            ValueError: Where GitHub publishes no such release.
        """
        release = f"tags/{tag}" if tag else "latest"

        try:
            with urlopen(requested(f"{cls.releases()}/{release}")) as response:
                return cls.model_validate_json(response.read())
        except HTTPError as error:
            error.close()

            if error.code != HTTPStatus.NOT_FOUND:
                raise

            raise ValueError(
                f"{cls.repository()} publishes no release {tag or ''}".rstrip()
            ) from error

    @classmethod
    def releases(cls) -> str:
        """
        Spells the address of the releases of *SquiRtL*'s repository under
        GitHub's REST API.
        """
        return f"https://api.github.com/repos/{cls.repository()}/releases"

    @staticmethod
    def repository() -> str:
        """
        Reads the owner and the name of *SquiRtL*'s repository, as
        `owner/name`, from the package metadata's `Repository` address.
        """
        return urlparse(addresses()["Repository"]).path.strip("/")

    @classmethod
    def retrieve(cls, name: str, folder: Path = Run.folder) -> Run:
        """
        Fetches the run `name` names into `folder` through `fetch`, from
        the first release `listed` reads whose assets hold its tar and whose
        manifest lists it. A run `folder` already holds reads no release.

        Raises:
            HTTPError: Where GitHub answers with an error, as `listed`
                       raises.
            ValueError: Where no published release attaches the run, naming
                        it, beside each error `fetch` raises.
        """
        if (directory := folder / name).exists():
            return checked(directory, name)

        for release in cls.listed():
            if name + PackedRun.suffix in {asset.name for asset in release.assets}:
                for run in release.manifest.packed:
                    if run.name == name:
                        return release.fetch(run, folder)

        raise ValueError(f"No published release attaches the run {name}")


class Selector(Record):
    """
    The settings selecting among a release's trained runs, each one left
    unset matching every run.
    """

    agent: Algorithm | None = None
    """
    The agent the run trained.
    """

    seed: NonNegativeInt | None = None
    """
    The seed the run's random draws derive from.
    """

    start: Start | None = None
    """
    Where the run's training episodes start.
    """

    def matches(self, run: RunListing) -> bool:
        """
        Decides whether `run` holds every setting the selector sets.
        """
        return all(value in {None, getattr(run, name)} for name, value in self)


class RunSelection(Record):
    """
    The runs a command reads, from the run directories it names or from the
    runs of the release it names that its selector matches, fetching each
    run `Run.folder` does not hold.
    """

    directories: tuple[Path, ...] = ()
    """
    The directory of each run.
    """

    release: str | None = None
    """
    The tag of the release to read the runs from.
    """

    selector: Selector | None = None
    """
    The settings selecting among the release's runs, or `None` for the
    default selection.
    """

    @cached_property
    def published(self) -> GithubRelease:
        """
        Reads the release `release` names, or the latest one where it is
        `None`.
        """
        return GithubRelease.read(self.release)

    def every(self) -> tuple[Run, ...]:
        """
        Reads every run the selection names, its selector's matches, or,
        with no selector, every run of the recommended run's agent and
        start.

        Raises:
            ValueError: Where no run of the release matches.
        """
        if self.directories:
            return tuple(map(Run.read, self.directories))

        release     = self.published
        recommended = release.manifest.recommended

        return tuple(
            release.fetch(run)
            for run in release.matched(
                self.selector or Selector(
                    agent = recommended.agent,
                    start = recommended.start
                )
            )
        )

    def one(self) -> Run:
        """
        Reads the one run the selection names, its directory, its selector's
        one match, or, with no selector, the recommended run.

        Raises:
            ValueError: Where no run of the release matches, or more than
                        one does, naming each.
        """
        if self.directories:
            return Run.read(self.directories[0])

        release = self.published

        if self.selector is None:
            return release.fetch(release.manifest.recommended)

        match release.matched(self.selector):
            case (run,): return release.fetch(run)
            case runs:
                raise ValueError(
                    f"The selection matches more than one run of the release "
                    f"{release.tag}: {', '.join(run.name for run in runs)}"
                )

    @model_validator(mode="after")
    def sourced(self) -> Self:
        """
        Refuses a selection naming both run directories and a release, or
        neither, and a selector beside run directories.

        Raises:
            ValueError: Where it names both or neither, or a selector
                        without a release.
        """
        if bool(self.directories) == (self.release is not None):
            raise ValueError("Name either a run directory or --release, and not both")

        if self.selector is not None and self.release is None:
            raise ValueError(
                "--agent, --start, and --seed select among a release's runs"
            )

        return self
