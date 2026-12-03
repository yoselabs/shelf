"""Backends under test: a directory, an in-memory fake S3 client, and a real boto3 client against a moto HTTP server."""

from __future__ import annotations

import io
from typing import IO, TYPE_CHECKING, cast

import pytest
from any_objectstore import LocalStore, ObjectStore, S3Store

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping
    from pathlib import Path


_NOT_FOUND = "404"
_NO_SUCH_KEY = "NoSuchKey"


class _ClientError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class _Body(io.BytesIO):
    """Stands in for botocore's StreamingBody (read, close, context manager)."""


class FakeS3Client:
    """Just enough of a boto3 S3 client: head, upload, get and a paged list."""

    page_size = 2

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], tuple[bytes, dict[str, str]]] = {}

    def head_object(self, *, Bucket: str, Key: str) -> dict[str, object]:  # noqa: N803
        if (Bucket, Key) not in self.objects:
            raise _ClientError(_NOT_FOUND)
        data, meta = self.objects[(Bucket, Key)]
        return {"ContentLength": len(data), "Metadata": dict(meta)}

    def upload_fileobj(self, Fileobj: IO[bytes], Bucket: str, Key: str, ExtraArgs: Mapping[str, object] | None = None) -> None:  # noqa: N803
        self.objects[(Bucket, Key)] = (Fileobj.read(), dict(cast("Mapping[str, str]", (ExtraArgs or {}).get("Metadata", {}))))

    def get_object(self, *, Bucket: str, Key: str) -> dict[str, object]:  # noqa: N803
        if (Bucket, Key) not in self.objects:
            raise _ClientError(_NO_SUCH_KEY)
        return {"Body": _Body(self.objects[(Bucket, Key)][0])}

    def list_objects_v2(self, *, Bucket: str, Prefix: str = "", ContinuationToken: str | None = None) -> dict[str, object]:  # noqa: N803
        keys = sorted(k for (b, k) in self.objects if b == Bucket and k.startswith(Prefix))
        start = int(ContinuationToken or 0)
        page = keys[start : start + self.page_size]
        more = start + self.page_size < len(keys)
        out: dict[str, object] = {
            "Contents": [{"Key": k, "Size": len(self.objects[(Bucket, k)][0])} for k in page],
            "IsTruncated": more,
        }
        if more:
            out["NextContinuationToken"] = str(start + self.page_size)
        return out


@pytest.fixture(scope="session")
def moto_endpoint() -> Iterator[str]:
    pytest.importorskip("moto")
    from moto.server import ThreadedMotoServer  # noqa: PLC0415

    server = ThreadedMotoServer(port=0, verbose=False)
    server.start()
    host, port = server.get_host_and_port()
    yield f"http://{host}:{port}"
    server.stop()


@pytest.fixture(params=["local", "fake_s3", "moto_s3"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> ObjectStore:
    if request.param == "local":
        return LocalStore(tmp_path / "objects")
    if request.param == "fake_s3":
        return S3Store(FakeS3Client(), "bkt", prefix="archive")
    endpoint = request.getfixturevalue("moto_endpoint")
    s3 = S3Store.connect(
        endpoint_url=endpoint,
        bucket="b" + tmp_path.name.lower().replace("_", "-")[-20:],
        access_key_id="k",
        secret_access_key="s",
        region="us-east-1",
    )
    s3._client.create_bucket(Bucket=s3.bucket)  # type: ignore[attr-defined]
    return s3
