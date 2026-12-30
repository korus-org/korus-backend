"""앱 서버와 모니터링 서버로 보낼 배포 번들(app.tar.gz, monitoring.tar.gz)을 만듭니다.

python .github/scripts/build_bundles.py <출력 폴더>

번들 규칙은 korus-infra의 작업표(INFRA-010)에 있습니다. 압축을 풀면 바로 compose 프로젝트
폴더이고, 쓸 compose 파일은 .env의 COMPOSE_FILE에 적습니다. 비밀값은 넣지 않습니다.
"""

import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# 번들마다 (담을 경로, 떼어 낼 앞부분, 쓸 compose 파일)
BUNDLES = {
    "app": (
        ("compose.server.yaml", "monitoring/alloy/server"),
        "",
        "compose.server.yaml",
    ),
    "monitoring": (
        ("monitoring",),
        "monitoring/",
        "compose.yaml:compose.server.yaml:compose.logs.yaml:compose.logs.server.yaml",
    ),
}


def list_tracked_files(paths: tuple[str, ...]) -> list[str]:
    """Git이 관리하는 파일만 고릅니다. 개인 컴퓨터의 .env 같은 파일이 섞이지 않습니다."""
    output = subprocess.run(
        ["git", "ls-files", "-z", "--", *paths],
        cwd=ROOT,
        check=True,
        capture_output=True,
    ).stdout
    return [name for name in output.decode().split("\0") if name]


def set_permissions(info: tarfile.TarInfo) -> tarfile.TarInfo:
    """컨테이너는 root가 아닌 계정으로 설정 파일을 읽으므로 읽기 권한을 고정합니다."""
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    info.mode = 0o755 if info.isdir() else 0o644
    return info


def build_bundle(name: str, output_dir: Path) -> None:
    paths, prefix, compose_files = BUNDLES[name]
    with tempfile.TemporaryDirectory() as staging:
        for file in list_tracked_files(paths):
            if file.endswith(".env.example"):
                continue
            target = Path(staging, file.removeprefix(prefix))
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / file, target)
        Path(staging, ".env").write_text(
            f"COMPOSE_FILE={compose_files}\n", encoding="utf-8", newline="\n"
        )
        with tarfile.open(output_dir / f"{name}.tar.gz", "w:gz") as archive:
            archive.add(staging, arcname=".", filter=set_permissions)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: build_bundles.py <출력 폴더>")
    output_dir = Path(sys.argv[1])
    output_dir.mkdir(parents=True, exist_ok=True)
    for name in BUNDLES:
        build_bundle(name, output_dir)
