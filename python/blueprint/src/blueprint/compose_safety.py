from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import stream_proc

from blueprint import compose_model, image_exceptions
from blueprint.dockerfile_stages import stages

if TYPE_CHECKING:
    import subprocess


def build_targets(repo: Path) -> dict[str, set[str]]:
    return compose_model.targets(repo, compose_model.parse(repo, compose_model.files()))


def inputs(repo: Path, files: list[str], conftest: str) -> list[dict[str, object]]:
    documents = compose_model.parse(repo, files, conftest)
    result: list[dict[str, object]] = []
    for bundle in compose_model.bundles(documents):
        doc, path = bundle.contents, bundle.paths[0]
        jobs = compose_model.one_shots(doc)
        for name, value in compose_model.table(doc.get("services")).items():
            service = compose_model.table(value)
            service["x-blueprint-one-shot"] = name in jobs
            service["x-blueprint-image-healthcheck"] = False
            selected = compose_model.own_dockerfile(repo, path, name, service, documents)
            if selected:
                dockerfile, target = selected
                if dockerfile.is_relative_to(repo.resolve()) and dockerfile.is_file():
                    found = stages(dockerfile)
                    stage = next((s for s in found if s.name.lower() == target.lower()), None) if target else next(iter(found[-1:]), None)
                    service["x-blueprint-image-healthcheck"] = stage.healthcheck if stage else False
        result.append({"path": bundle.label, "contents": doc})
    result.append({"path": ".config/blueprint.toml", "contents": {"override": [o.as_dict() for o in image_exceptions.overrides(repo)]}})
    return result


def check(repo: Path, files: list[str], *, conftest: str = "conftest") -> subprocess.CompletedProcess[str]:
    data = inputs(repo, files, conftest)
    policy = Path(__file__).parent / "recipes/compose_policy.rego"
    return stream_proc.completed(
        [conftest, "test", "--policy", str(policy), "--parser", "json", "-"],
        input=json.dumps({"blueprint_files": data}),
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check Compose safety with main files, additions and local Dockerfile healthchecks.")
    parser.add_argument("files", nargs="*")
    args = parser.parse_args(argv)
    done = check(Path.cwd(), args.files or compose_model.files())
    sys.stdout.write(done.stdout)
    sys.stderr.write(done.stderr)
    return done.returncode


if __name__ == "__main__":
    sys.exit(main())
