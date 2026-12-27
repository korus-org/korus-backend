"""배포 번들만으로 서버에서 실행할 수 있는지 확인합니다.

compose 파일에 새 설정 파일이나 필수 환경 변수를 더하고 번들이나 배포 스크립트에 반영하지
않으면, 병합한 뒤 서버에서야 실패합니다. 여기서 먼저 잡습니다.
"""

import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

# korus-infra의 server-deploy.sh가 서버에서 넘기는 환경 변수입니다. 여기에 없는 값을 필수로 만들면
# 배포가 실패하므로, 늘릴 때는 korus-infra를 함께 고칩니다.
SERVER_ENVIRONMENT = {
    "app": {
        "BACKEND_IMAGE": "example.invalid/korus-backend@sha256:" + "0" * 64,
        "CORS_ALLOW_ORIGINS": "https://app.example.com",
        "LOKI_URL": "http://10.42.10.10:3100",
        "EC2_INSTANCE_ID": "i-0123456789abcdef0",
    },
    "monitoring": {
        "GRAFANA_ADMIN_PASSWORD": "test-password",
        "DISCORD_WEBHOOK_URL": "https://discord.example.com/api/webhooks/test",
        "GRAFANA_ROOT_URL": "https://monitor.example.com/",
    },
}
# 배포 스크립트가 이 이름으로 상태를 확인합니다.
SERVICES = {
    "app": {"app", "alloy"},
    "monitoring": {"prometheus", "grafana", "loki"},
}
# 번들 밖에서 가져와도 되는, 서버에 원래 있는 폴더입니다.
SERVER_PATHS = {"/var/lib/docker/containers"}


@pytest.fixture(scope="module")
def bundles(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """번들을 만들어 서버처럼 풀어 놓습니다."""
    output_dir = tmp_path_factory.mktemp("bundles")
    subprocess.run(
        [sys.executable, ROOT / ".github/scripts/build_bundles.py", output_dir],
        check=True,
    )
    extracted = {}
    for name in SERVICES:
        extracted[name] = output_dir / name
        with tarfile.open(output_dir / f"{name}.tar.gz") as archive:
            archive.extractall(extracted[name], filter="data")
    return extracted


def test_bundles_have_no_secret_files(bundles: dict[str, Path]) -> None:
    for bundle in bundles.values():
        env_files = [
            path.relative_to(bundle).as_posix() for path in bundle.rglob("*.env*")
        ]
        assert env_files == [".env"]
        lines = (bundle / ".env").read_text(encoding="utf-8").splitlines()
        assert [line.split("=")[0] for line in lines] == ["COMPOSE_FILE"]


@pytest.mark.skipif(shutil.which("docker") is None, reason="docker 명령이 없습니다.")
@pytest.mark.parametrize("name", sorted(SERVICES))
def test_bundle_runs_on_its_own(bundles: dict[str, Path], name: str) -> None:
    bundle = bundles[name].resolve()
    # 개발자 컴퓨터의 환경 변수가 섞이지 않도록 필요한 값만 넘깁니다.
    environment = {
        key: os.environ[key]
        for key in ("PATH", "HOME", "SYSTEMROOT", "USERPROFILE", "DOCKER_CONFIG")
        if key in os.environ
    }
    result = subprocess.run(
        ["docker", "compose", "config", "--format", "json"],
        cwd=bundle,
        env=environment | SERVER_ENVIRONMENT[name],
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode == 0, result.stderr

    services = json.loads(result.stdout)["services"]
    assert set(services) == SERVICES[name]
    missing = [
        volume["source"]
        for service in services.values()
        for volume in service.get("volumes", [])
        if volume["type"] == "bind"
        and volume["source"] not in SERVER_PATHS
        and not (
            Path(volume["source"]).resolve().is_relative_to(bundle)
            and Path(volume["source"]).exists()
        )
    ]
    assert not missing, f"번들에 없는 파일을 씁니다: {missing}"
