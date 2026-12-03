"""S3Store: objects in a bucket of any S3-compatible service; the sha256 rides as object metadata."""

from __future__ import annotations

from typing import IO, TYPE_CHECKING, Protocol, TypedDict, cast

from any_objectstore._base import ObjectInfo, ObjectMissingError, ObjectStore

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

_MISSING = {"404", "NoSuchKey", "NotFound"}


class _Listed(TypedDict):
    Key: str
    Size: int  # one entry of list_objects_v2's Contents


class S3Client(Protocol):
    """The slice of a boto3 S3 client this store calls (so a fake, or a client set up elsewhere, can stand in)."""

    def head_object(self, *, Bucket: str, Key: str) -> Mapping[str, object]: ...  # noqa: N803
    def upload_fileobj(self, Fileobj: IO[bytes], Bucket: str, Key: str, ExtraArgs: Mapping[str, object] | None = None) -> None: ...  # noqa: N803
    def get_object(self, *, Bucket: str, Key: str) -> Mapping[str, object]: ...  # noqa: N803
    def list_objects_v2(self, *, Bucket: str, Prefix: str = "", ContinuationToken: str | None = None) -> Mapping[str, object]: ...  # noqa: N803


def _code(exc: Exception) -> str:
    return str(getattr(exc, "response", {}).get("Error", {}).get("Code", ""))


class S3Store(ObjectStore):
    """A bucket (and optional key prefix) as an object store.

    ``S3Store.connect`` builds a boto3 client for an endpoint (Backblaze B2: ``https://s3.<region>.backblazeb2.com``);
    ``S3Store(client, bucket)`` takes any client with the calls in ``S3Client``. Concurrent puts of the same key race
    benignly when the key is derived from the content hash: both write the same bytes.
    """

    def __init__(self, client: S3Client, bucket: str, *, prefix: str = "") -> None:
        self._client = client
        self.bucket = bucket
        self._prefix = prefix.strip("/") + "/" if prefix.strip("/") else ""

    @classmethod
    def connect(
        cls,
        *,
        endpoint_url: str,
        bucket: str,
        access_key_id: str,
        secret_access_key: str,
        region: str | None = None,
        prefix: str = "",
    ) -> S3Store:
        try:
            import boto3  # noqa: PLC0415 - optional extra, imported only when connecting
        except ImportError as exc:
            msg = "S3Store.connect needs boto3: install any-objectstore[s3]"
            raise ImportError(msg) from exc
        client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
            region_name=region,
        )
        return cls(client, bucket, prefix=prefix)

    def _k(self, key: str) -> str:
        return self._prefix + key

    def backend_stat(self, key: str) -> ObjectInfo | None:
        try:
            head = self._client.head_object(Bucket=self.bucket, Key=self._k(key))
        except Exception as exc:
            if _code(exc) in _MISSING:
                return None
            raise
        meta = cast("Mapping[str, str] | None", head.get("Metadata")) or {}
        return ObjectInfo(key, cast("int", head["ContentLength"]), meta.get("sha256"))

    def backend_write(self, key: str, stream: IO[bytes], sha256: str) -> None:
        self._client.upload_fileobj(stream, self.bucket, self._k(key), ExtraArgs={"Metadata": {"sha256": sha256}})

    def backend_open(self, key: str) -> IO[bytes]:
        try:
            body = self._client.get_object(Bucket=self.bucket, Key=self._k(key))["Body"]
        except Exception as exc:
            if _code(exc) in _MISSING:
                raise ObjectMissingError(key) from None
            raise
        return cast("IO[bytes]", body)  # botocore's StreamingBody: read(n), close(), context manager

    def backend_list(self, prefix: str) -> Iterator[ObjectInfo]:
        token: str | None = None
        while True:
            where = self._k(prefix)
            if token:
                page = self._client.list_objects_v2(Bucket=self.bucket, Prefix=where, ContinuationToken=token)
            else:
                page = self._client.list_objects_v2(Bucket=self.bucket, Prefix=where)
            listed: list[_Listed] = cast("list[_Listed]", page.get("Contents") or [])
            for item in listed:
                yield ObjectInfo(item["Key"][len(self._prefix) :], item["Size"])
            if not page.get("IsTruncated"):
                return
            token = cast("str", page["NextContinuationToken"])
