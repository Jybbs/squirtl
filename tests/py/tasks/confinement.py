"""
Pins the confinement `confine_mise` puts the real `mise` under, meaning that
no config a `mise` variable in the shell running the suite names reaches a
confined run.
"""

from collections.abc import Callable
from pathlib         import Path
from pytest          import MonkeyPatch, mark, param
from subprocess      import run


@mark.parametrize(
    "name, location",
    [
        param("MISE_CONFIG_DIR", "config.toml", id="config-dir"),
        param("MISE_GLOBAL_CONFIG_FILE", "global.toml", id="global-file"),
        param("MISE_SYSTEM_CONFIG_DIR", "config.toml", id="system-dir")
    ]
)
def test_confined_mise_ignores_the_config_a_shell_variable_names(
    confine_mise      : Callable[[Path, Path], None],
    install_stand_ins : Callable[..., Path],
    location          : str,
    monkeypatch       : MonkeyPatch,
    name              : str,
    tmp_path          : Path
):
    """
    Pins that a config the shell names through `name`, which sets `LEAKED`,
    leaves `LEAKED` unset in the environment a confined `mise` hands a
    command, so a developer's global config installs and exports nothing.
    """
    (outside := tmp_path / "outside").mkdir()
    (outside / location).write_text('[env]\nLEAKED = "1"\n', encoding="utf-8")

    (checkout := tmp_path / "checkout" / ".mise").mkdir(parents=True)
    (checkout / "config.toml").write_text("", encoding="utf-8")

    monkeypatch.setenv(
        name,
        str(outside / location if name.endswith("FILE") else outside)
    )
    confine_mise(checkout.parent, install_stand_ins("stand-in.sh", "uv"))
    monkeypatch.chdir(checkout.parent)

    assert run(
        ["mise", "x", "--", "sh", "-c", 'echo "${LEAKED-unset}"'],
        capture_output = True,
        check          = True,
        text           = True
    ).stdout.strip() == "unset"
