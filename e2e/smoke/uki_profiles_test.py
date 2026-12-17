"""Checks that the public UKI metadata of a consumer release lists its default and its own UKI profiles."""

import json
import pathlib
import sys


def main() -> None:
    metadata = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
    assert metadata["format_version"] == "mkosi-uki-metadata-v3", metadata["format_version"]
    root_hash = metadata["root_hash"]
    main_profile, shell, install = metadata["profiles"]
    assert (main_profile["index"], main_profile["id"]) == (0, "main"), main_profile
    arguments = main_profile["cmdline"].split()
    assert "roothash={}".format(root_hash) in arguments, arguments
    assert (shell["index"], shell["id"], shell["title"]) == (1, "initrd-shell", "Emergency shell in the initrd"), shell
    assert shell["cmdline"].split() == [*arguments, "rd.systemd.unit=emergency.target"], shell["cmdline"]
    assert (install["index"], install["id"], install["title"]) == (2, "rules-mkosi-install", "Install"), install


if __name__ == "__main__":
    main()
