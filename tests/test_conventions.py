"""AGENTS.md에 정한 폴더 구조와 이름을 코드가 지키는지 검사합니다.

실패하면 이 파일을 고치지 말고, 오류에 나온 코드를 AGENTS.md에 맞게 고칩니다.
"""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
APP = ROOT / "app"
GUIDE = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")
# 파이썬 파일이 없는 폴더(__pycache__만 남은 폴더)는 검사하지 않도록 파일에서 시작합니다.
FILES = sorted(path.relative_to(APP) for path in APP.rglob("*.py"))

MAX_FILE_LINES = 300
# Antigravity는 규칙 파일의 24,000바이트 뒤를 알리지 않고 잘라 냅니다. Windows 줄바꿈까지 고려해 조금 낮게 둡니다.
MAX_GUIDE_BYTES = 23_500


def list_folders(parent: str) -> list[str]:
    return sorted(
        {p.parts[1] for p in FILES if p.parts[0] == parent and len(p.parts) > 2}
    )


def get_banned_names() -> dict[str, str]:
    """AGENTS.md의 '쓰지 않는 이름' 표를 {쓰지 않는 이름: 대신 쓸 이름}으로 읽습니다."""
    banned: dict[str, str] = {}
    in_table = False
    for line in GUIDE.splitlines():
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if not line.startswith("|"):
            in_table = False
        elif cells[-1] == "쓰지 않는 이름":
            in_table = True
        elif in_table:
            banned |= dict.fromkeys(re.findall(r"`(.+?)`", cells[-1]), cells[0])
    return banned


def list_function_names(file: Path) -> list[str]:
    """라이브러리 클래스를 상속한 메서드는 이름이 정해져 있을 수 있어 뺍니다."""
    names: list[str] = []
    for node in ast.parse((APP / file).read_text(encoding="utf-8")).body:
        is_own_class = isinstance(node, ast.ClassDef) and not node.bases
        for item in node.body if is_own_class else [node]:
            if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef):
                names.append(item.name)
    return names


def test_folders_match_guide() -> None:
    top_folders = {p.parts[0] for p in FILES if len(p.parts) > 1}
    unknown = top_folders - {"ai", "api", "core", "db", "features"}
    assert not unknown, f"app/ 바로 아래에 새 폴더를 만들지 않습니다: {unknown}"

    missing = [
        f"app/{parent}/{name}/"
        for parent in ("features", "ai")
        for name in list_folders(parent)
        if f"\n    {name}/" not in GUIDE or f"\n    {name}/" not in README
    ]
    assert not missing, f"AGENTS.md와 README의 폴더 구조에 추가합니다: {missing}"


def test_features_have_base_files() -> None:
    missing = [
        f"app/features/{name}/{file}"
        for name in list_folders("features")
        for file in ("router.py", "schemas.py", "service.py")
        if Path("features", name, file) not in FILES
    ]
    assert not missing, f"기능 폴더의 기본 파일이 없습니다: {missing}"


def test_files_are_small_and_shallow() -> None:
    problems = []
    for file in FILES:
        lines = len((APP / file).read_text(encoding="utf-8").splitlines())
        if lines > MAX_FILE_LINES:
            problems.append(
                f"app/{file.as_posix()}: {lines}줄입니다. {MAX_FILE_LINES}줄 이하로 나눕니다."
            )
        if len(file.parts) > 4:
            problems.append(
                f"app/{file.as_posix()}: 하위 폴더 안에 폴더를 만들지 않습니다."
            )
    assert not problems, "\n".join(problems)


def test_init_files_have_only_description() -> None:
    problems = [
        f"app/{file.as_posix()}"
        for file in FILES
        if file.name == "__init__.py"
        for node in ast.parse((APP / file).read_text(encoding="utf-8")).body
        if not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant))
    ]
    assert not problems, (
        "__init__.py에는 폴더 설명만 적고, 이름은 만든 파일에서 바로 import합니다: "
        f"{sorted(set(problems))}"
    )


def test_names_follow_guide() -> None:
    banned = get_banned_names()
    assert {"utils.py", "fetch_"} <= banned.keys(), (
        "AGENTS.md에서 '쓰지 않는 이름' 표를 찾지 못했습니다."
    )

    problems = []
    for file in FILES:
        for name in (*file.parts[2:-1], file.stem):
            if f"{name}.py" in banned:
                problems.append(f"app/{file.as_posix()} → {banned[f'{name}.py']}")
        for name in list_function_names(file):
            for verb, replacement in banned.items():
                if f"{name.lstrip('_')}_".startswith(verb):
                    problems.append(f"app/{file.as_posix()}: {name} → {replacement}")
    assert not problems, "AGENTS.md의 이름으로 바꿉니다.\n" + "\n".join(problems)


def test_guide_fits_agent_limit() -> None:
    size = (ROOT / "AGENTS.md").stat().st_size
    assert size <= MAX_GUIDE_BYTES, (
        f"AGENTS.md가 {size}바이트입니다. {MAX_GUIDE_BYTES}바이트를 넘으면 "
        "에이전트가 뒷부분을 읽지 못할 수 있으니 줄입니다."
    )
