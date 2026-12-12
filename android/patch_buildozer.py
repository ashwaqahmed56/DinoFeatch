"""
Work around Buildozer <=1.6.0 failing on Android SDK preview build-tools (e.g. 38.0.0-rc1).

packaging.version.parse("38.0.0-rc1") normalizes to "38.0.0rc1" (without the hyphen),
causing `sdkmanager "build-tools;38.0.0rc1"` to fail and leaving Aidl missing.
Filtering out prerelease build-tools versions selects the latest stable build-tools.
"""
import pathlib
import sys


def patch_android_target(target_path: pathlib.Path) -> bool:
    src = target_path.read_text(encoding="utf-8")
    marker = "if not _bt_ver.is_prerelease:"
    if marker in src:
        print(f"Buildozer already patched: {target_path}")
        return False

    old = "            build_tools_versions.append(parse(version))"
    new = (
        "            _bt_ver = parse(version)\n"
        "            if not _bt_ver.is_prerelease:\n"
        "                build_tools_versions.append(_bt_ver)"
    )
    if old not in src:
        raise RuntimeError(f"Expected build-tools line not found in {target_path}")
    target_path.write_text(src.replace(old, new, 1), encoding="utf-8")
    print(f"Patched Buildozer build-tools filter: {target_path}")
    return True


def main() -> int:
    import buildozer.targets.android as android_target

    patch_android_target(pathlib.Path(android_target.__file__))
    return 0


if __name__ == "__main__":
    sys.exit(main())
