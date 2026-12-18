"""The manifest and the notice at the root of the public bucket.

Each is written whole in one request, so a reader sees either the old object
or the new one. They are served with a short cache lifetime, since the
manifest changes every night.
"""

from lamp_storage import ObjectNotFoundError, Store, WebHeaders

from .manifest import NOTICE, Manifest, decode, encode

MANIFEST_KEY = "index.json"
NOTICE_KEY = "NOTICE.txt"
MANIFEST_HEADERS = WebHeaders("application/json", "public, max-age=300")
NOTICE_HEADERS = WebHeaders("text/plain; charset=utf-8", "public, max-age=300")


class ManifestStore:
    def __init__(self, public: Store) -> None:
        self._public = public

    def load(self) -> Manifest | None:
        """The manifest in the bucket, or None before the first one is written.

        Raises InvalidManifestError when it can't be read in full, and
        StorageError when the bucket fails.
        """
        try:
            data = self._public.get(MANIFEST_KEY)
        except ObjectNotFoundError:
            return None
        return decode(data)

    def save(self, manifest: Manifest) -> None:
        """Write the manifest, then the notice it carries. Raises StorageError."""
        self._public.put(MANIFEST_KEY, encode(manifest), MANIFEST_HEADERS)
        self._public.put(NOTICE_KEY, (NOTICE + "\n").encode(), NOTICE_HEADERS)
