"""Resolve public stable releases, then import the exact verified bundles."""
import base64
import configparser
import gzip
import hashlib
import html
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

BASE = "https://skyarse.github.io/flatpak-repo/"
APPS = json.loads(Path("apps.json").read_text())
OUT = Path("site")
REPO = OUT / "repo"
WORK = Path("work")
LEGACY = "io.github.skyarse.ArchiveSearch"
LEGACY_SHA = "3d4e3b095ed762f9c7cf6f9cf0cb893dad45303f90ee3f86d1d0fa297de4b2ef"
ARCH = "x86_64"
MAX_BYTES = 950_000_000


def require(ok, message):
    if not ok:
        raise ValueError(message)


def run(*args, data=None):
    return subprocess.check_output(args, input=data)


def ostree(*args):
    return run("ostree", f"--repo={REPO}", *args)


def ref(app):
    return f"app/{app}/{ARCH}/stable"


def download(url, limit, digest=None):
    require(url.startswith("https://"), "Only HTTPS URLs are allowed")
    headers = {"User-Agent": "Skyarse-Apps-Publisher"}
    token = os.environ.get("GH_TOKEN", "")
    if token and url.startswith("https://api.github.com/"):
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=90) as response:
        require(response.url.startswith("https://"), "Insecure redirect")
        data = response.read(limit + 1)
    require(0 < len(data) <= limit, "Unexpected download size")
    if digest:
        require(hashlib.sha256(data).hexdigest() == digest, f"SHA-256 mismatch for {url}")
    return data


def resolve(app, release):
    config = APPS[app]
    tag = release["tag_name"]
    require(not release["draft"] and not release["prerelease"], "Stable releases only")
    require(re.fullmatch(r"v\d+\.\d+\.\d+", tag), "Unexpected release tag")
    name = config["asset"].format(version=tag[1:])
    assets = {asset["name"]: asset for asset in release["assets"]}
    result = {"tag": tag}
    for asset, field in [(name, "bundle"), ("SHA256SUMS", "checksums")]:
        require(asset in assets, f"Missing release asset {asset} for {app}")
        expected = f"https://github.com/skyarse/{config['project']}/releases/download/{tag}/{asset}"
        require(assets[asset]["browser_download_url"] == expected, "Unexpected download URL")
        digest = assets[asset]["digest"]
        require(digest and re.fullmatch("sha256:[0-9a-f]{64}", digest), "Missing asset digest")
        result[field] = digest[7:]
    return result


def compare(previous, current):
    for app, old in previous.items():
        require(app in current, f"Refusing to drop {app}")
        new = current[app]
        version = lambda item: tuple(map(int, item["tag"][1:].split(".")))
        require(version(new) >= version(old), f"Rollback for {app}")
        if old["tag"] == new["tag"]:
            require(old["bundle"] == new["bundle"], f"Replaced release for {app}")


def plan():
    require(APPS, "Empty catalog")
    current = {}
    for app, config in APPS.items():
        api = f"https://api.github.com/repos/skyarse/{config['project']}/releases/latest"
        current[app] = resolve(app, json.loads(download(api, 4_000_000)))
    try:
        previous = json.loads(download(BASE + "versions.json", 1_000_000))
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
        previous = {}
    compare(previous, current)
    print(json.dumps(current, sort_keys=True, separators=(",", ":")))
    if "GITHUB_OUTPUT" in os.environ:
        with open(os.environ["GITHUB_OUTPUT"], "a") as output:
            print(f"changed={str(current != previous).lower()}", file=output)


def fetch(app, release):
    config = APPS[app]
    version = release["tag"][1:]
    require(re.fullmatch(r"\d+\.\d+\.\d+", version), "Invalid version")
    name = config["asset"].format(version=version)
    root = f"https://github.com/skyarse/{config['project']}/releases/download/v{version}/"
    sums = download(root + "SHA256SUMS", 262144, release["checksums"]).decode()
    matches = [line.split()[0] for line in sums.splitlines()
               if len(line.split()) == 2 and line.split()[1] in (name, "*" + name)]
    require(matches == [release["bundle"]], f"Invalid checksum file for {app}")
    if app == LEGACY and version == "0.1.0":
        require(release["bundle"] == LEGACY_SHA, "Unexpected Archive Scout 0.1.0 build")
    bundle = WORK / name
    bundle.write_bytes(download(root + name, MAX_BYTES, release["bundle"]))
    return bundle


def prepare(releases):
    require(set(releases) == set(APPS) and releases, "Incomplete release set")
    OUT.mkdir()
    WORK.mkdir()
    ostree("init", "--mode=archive")
    expected = set()
    for app, release in releases.items():
        bundle = fetch(app, release)
        run("flatpak", "build-import-bundle", "--no-update-summary", REPO, bundle)
        expected.add(ref(app))
        require(set(ostree("refs").decode().splitlines()) == expected, "Unexpected Flatpak ref")
        meta = configparser.ConfigParser(interpolation=None)
        meta.read_string(ostree("cat", ref(app), "/metadata").decode())
        require(meta["Application"]["name"] == app, "Mismatched application ID")
        print(app, release["tag"], ostree("rev-parse", ref(app)).decode().strip())
    (WORK / "unpacked").mkdir()
    for app in releases:
        ostree("checkout", "-U", "--disable-cache", "--force-copy", ref(app), WORK / "unpacked" / app)
    run("flatpak", "build-update-repo", "--no-update-summary", REPO)
    for branch in ("appstream", "appstream2"):
        catalog(branch, releases)
    ostree("prune", "--refs-only")
    ostree("fsck")
    (OUT / "versions.json").write_text(json.dumps(releases, sort_keys=True) + "\n")
    make_site(releases)
    size_check()


def legacy_component(tree, icons):
    # The original upstream 0.1.0 bundle predates AppStream. Keep its commit intact.
    component = ET.parse("legacy/Archive-Scout.xml").getroot()
    tree.append(component)
    svg = ostree("cat", ref(LEGACY), f"/files/share/icons/hicolor/scalable/apps/{LEGACY}.svg")
    for size in (64, 128):
        png = run("rsvg-convert", "-w", str(size), "-h", str(size), data=svg)
        (icons / f"{size}x{size}" / f"{LEGACY}.png").write_bytes(png)


def catalog(branch, releases):
    target = f"{branch}/{ARCH}"
    folder = WORK / branch
    ostree("checkout", "-U", "--disable-cache", "--force-copy", target, folder)
    compressed = branch == "appstream"
    xml = folder / ("appstream.xml.gz" if compressed else "appstream.xml")
    data = xml.read_bytes()
    tree = ET.fromstring(gzip.decompress(data) if compressed else data)
    if releases.get(LEGACY, {}).get("bundle") == LEGACY_SHA:
        legacy_component(tree, folder / "icons")
        data = ET.tostring(tree, encoding="utf-8", xml_declaration=True)
        if compressed:
            data = gzip.compress(data, mtime=0)
        xml.write_bytes(data)
        ostree("commit", "--branch=" + target, "--parent=none", "--canonical-permissions",
               "--subject=Skyarse Apps", "--tree=dir=" + str(folder))
    components = tree.findall("component")
    require(sorted(c.findtext("id", "") for c in components) == sorted(releases),
            "Incomplete AppStream catalog")
    for item in components:
        app = item.findtext("id")
        require(item.findtext("bundle[@type='flatpak']") == ref(app), "Incorrect catalog ref")
        for field in ("name", "summary", "description/p"):
            require(item.findtext(field, "").strip(), f"Missing {field} for {app}")
        for size in (64, 128):
            name = f"{app}.png"
            require(any(icon.text == name for icon in item.findall("icon[@type='cached']")),
                    f"Missing icon reference for {app}")
            file = folder / "icons" / f"{size}x{size}" / name
            png = file.read_bytes()
            require(png.startswith(b"\x89PNG\r\n\x1a\n") and
                    struct.unpack(">II", png[16:24]) == (size, size), f"Invalid icon for {app}")
            if size == 128:
                shutil.copyfile(file, OUT / name)


def size_check():
    files = list(OUT.rglob("*"))
    require(not any(f.is_symlink() for f in files), "Unexpected symlink in Pages output")
    total = sum(f.stat().st_size for f in files if f.is_file())
    print(f"Pages size: {total} bytes")
    if total >= 800_000_000:
        print("::warning::GitHub Pages site exceeds 800 MB")
    require(total < MAX_BYTES, "Pages safety limit of 950 MB reached")


def make_site(releases):
    public_key = run("gpg", "--batch", "--dearmor", "--output", "-", "signing-key.asc")
    public = base64.b64encode(public_key).decode()
    url = BASE + "repo/"
    descriptor = ("[Flatpak Repo]\nVersion=1\nTitle=Skyarse Apps\n"
                  f"Url={url}\nHomepage={BASE}\nIcon={BASE}icon.svg\n"
                  f"DefaultBranch=stable\nGPGKey={public}\n")
    (OUT / "Skyarse.flatpakrepo").write_text(descriptor)
    cards = []
    for app, config in APPS.items():
        name = html.escape(config["name"])
        tag = html.escape(releases[app]["tag"])
        project = config["project"]
        settings = ("[Flatpak Ref]\nVersion=1\n"
                    f"Name={app}\nBranch=stable\nTitle={config['name']}\n"
                    f"Url={url}\nSuggestRemoteName=skyarse\nIsRuntime=false\n"
                    "RuntimeRepo=https://dl.flathub.org/repo/flathub.flatpakrepo\n"
                    f"GPGKey={public}\n")
        (OUT / f"{project}.flatpakref").write_text(settings)
        item = ET.parse(WORK / "appstream2/appstream.xml").find(f"./component[id='{app}']")
        summary = item.findtext("summary[@{http://www.w3.org/XML/1998/namespace}lang='ru']")
        summary = html.escape(summary or item.findtext("summary"))
        cards.append(f'<article><img src="{app}.png" alt=""><div><strong>{name}</strong> '
                     f'<small>{tag}</small><p>{summary}</p>'
                     f'<a href="{project}.flatpakref" download>Установить через Discover</a>'
                     '</div></article>')
    (OUT / "index.html").write_text(Path("index.html").read_text().replace(
        "<!-- apps -->", "\n".join(cards)))
    for asset in ["icon.svg", "signing-key.asc"]:
        shutil.copyfile(asset, OUT / asset)


def verify():
    staging = WORK / "verify"
    verify_repo = f"--repo={staging}"
    run("ostree", verify_repo, "init", "--mode=bare-user")
    run("ostree", verify_repo, "remote", "add", "--gpg-import=signing-key.asc",
        "--set=gpg-verify-summary=true", "skyarse", REPO.resolve().as_uri())
    refs = sorted([ref(app) for app in APPS] + ["appstream/x86_64", "appstream2/x86_64"])
    require(sorted(ostree("refs").decode().splitlines()) == refs, "Unexpected refs")
    run("ostree", verify_repo, "pull", "skyarse", *refs)
    run("ostree", verify_repo, "fsck")
    for item in refs:
        require(run("ostree", verify_repo, "rev-parse", "skyarse:" + item) ==
                ostree("rev-parse", item), "Client commit differs")
    size_check()
    print("Signed catalog and all commits verified")


if __name__ == "__main__":
    if sys.argv[1] == "plan":
        plan()
    elif sys.argv[1] == "prepare":
        prepare(json.loads(sys.stdin.read()))
    elif sys.argv[1] == "verify":
        verify()
    else:
        sys.exit("Expected plan, prepare or verify")
