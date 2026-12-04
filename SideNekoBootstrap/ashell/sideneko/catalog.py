"""Download the one IPA listed in SideNeko's release manifest."""

import hashlib
import json
import os
import re
import tempfile

from . import RAW, REPOSITORY, VERSION, http, state

BUNDLE_ID = "io.thanking157.sideneko"
RELEASES = f"https://github.com/{REPOSITORY}/releases/download/"
VERSION_PATTERN = r"v[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?"
SHA_PATTERN = r"[0-9a-f]{64}"
MAX_IPA = 512 << 20


class CatalogError(RuntimeError):
    pass


def client(timeout):
    return http.Client(timeout=timeout, user_agent="SideNeko/" + VERSION)


def sha256_of(path):
    with open(path, "rb") as source:
        digest = hashlib.sha256()
        for chunk in iter(lambda: source.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_small(connection, url, limit):
    response = connection.get(url)
    try:
        if not response.ok:
            raise CatalogError(f"SideNeko GitHub returned HTTP {response.status}.")
        data = bytearray()
        while True:
            chunk = response.chunk(limit + 1)
            if not chunk:
                return bytes(data)
            data.extend(chunk)
            if len(data) > limit:
                raise CatalogError("SideNeko release metadata is too large.")
    finally:
        response.close()


def release_asset(release):
    if not isinstance(release, dict) or release.get("available") is not True:
        raise CatalogError("There is no SideNeko IPA available for installation.")
    tag = release.get("version")
    digest = release.get("sha256")
    if (not isinstance(tag, str) or not re.fullmatch(VERSION_PATTERN, tag)
            or not isinstance(digest, str) or not re.fullmatch(SHA_PATTERN, digest)):
        raise CatalogError("SideNeko release metadata has an invalid version or SHA-256.")
    url = f"{RELEASES}{tag}/SideNeko.ipa"
    if release.get("downloadURL") != url:
        raise CatalogError("SideNeko release metadata has an unexpected IPA address.")
    return url, digest


def download(progress, check_cancel):
    connection = client(60)
    metadata = read_small(connection, RAW + "/docs/release.json", 16 << 10)
    try:
        url, expected = release_asset(json.loads(metadata))
    except ValueError as error:
        raise CatalogError("SideNeko release metadata could not be read.") from error

    target = state.path("SideNeko.ipa")
    if os.path.isfile(target) and sha256_of(target) == expected:
        return target

    response = connection.get(url)
    part = None
    try:
        if not response.ok:
            raise CatalogError(f"SideNeko IPA download returned HTTP {response.status}.")
        total = response.content_length() or 0
        digest = hashlib.sha256()
        received = 0
        with tempfile.NamedTemporaryFile(dir=state.home(), delete=False) as output:
            part = output.name
            while True:
                check_cancel()
                chunk = response.chunk()
                if not chunk:
                    break
                received += len(chunk)
                if received > MAX_IPA:
                    raise CatalogError("The SideNeko IPA exceeds the download limit.")
                output.write(chunk)
                digest.update(chunk)
                progress("Downloading SideNeko", received * 100 // total if total else 0)
        if (total and received != total) or digest.hexdigest() != expected:
            raise CatalogError("SideNeko IPA SHA-256 verification failed. Installation stopped.")
        os.replace(part, target)
        part = None
        return target
    finally:
        response.close()
        if part:
            os.unlink(part)
