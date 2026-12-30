import os
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET

from pathlib import Path
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI(title="AI Testing Service")

REPO_URL = os.getenv("REPO_URL", "")


class TestRequest(BaseModel):
    action: str
    pr_number: int
    head_sha: str
    head_ref: str


def run_command(command, cwd=None, timeout=180):
    return subprocess.run(
        command,
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=timeout
    )


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "service": "Python Testing Service"
    }


@app.post("/run-tests")
def run_tests(request: TestRequest):

    # Chỉ xử lý các sự kiện PR được hỗ trợ
    if request.action not in ["opened", "synchronize", "reopened"]:
        return {
            "status": "SKIPPED",
            "reason": "Unsupported PR action"
        }

    # Kiểm tra SHA của commit
    if not re.fullmatch(r"[0-9a-fA-F]{40}", request.head_sha):
        raise HTTPException(
            status_code=400,
            detail="Invalid commit SHA"
        )

    if not REPO_URL.startswith("https://github.com/"):
        raise HTTPException(
            status_code=500,
            detail="Repository URL is not configured"
        )

    with tempfile.TemporaryDirectory() as temp_dir:

        try:
            # 1. Clone repository
            clone = run_command(
                [
                    "git", "clone",
                    "--no-checkout",
                    "--filter=blob:none",
                    REPO_URL,
                    temp_dir
                ],
                timeout=90
            )

            if clone.returncode != 0:
                raise RuntimeError(clone.stderr)

            # 2. Lấy đúng commit của Pull Request
            fetch = run_command(
                ["git", "fetch", "--depth=1", "origin",
                 request.head_sha],
                cwd=temp_dir,
                timeout=90
            )

            if fetch.returncode != 0:
                raise RuntimeError(fetch.stderr)

            checkout = run_command(
                ["git", "checkout", "--detach", "FETCH_HEAD"],
                cwd=temp_dir
            )

            if checkout.returncode != 0:
                raise RuntimeError(checkout.stderr)

            # 3. Tạo môi trường Python riêng
            venv_path = Path(temp_dir) / ".venv"

            run_command(
                ["python", "-m", "venv", str(venv_path)],
                cwd=temp_dir
            )

            python = str(venv_path / "bin" / "python")

            # 4. Cài dependency của project
            requirements = Path(temp_dir) / "requirements.txt"

            if requirements.exists():
                install = run_command(
                    [python, "-m", "pip", "install",
                     "-r", str(requirements)],
                    cwd=temp_dir,
                    timeout=180
                )

                if install.returncode != 0:
                    raise RuntimeError(install.stderr)

            # Đảm bảo pytest được cài
            run_command(
                [python, "-m", "pip", "install", "pytest"],
                cwd=temp_dir,
                timeout=180
            )

            # 5. Chạy test
            test_result = run_command(
                [
                    python, "-m", "pytest",
                    "tests/",
                    "-v",
                    "--junitxml=test-report.xml"
                ],
                cwd=temp_dir,
                timeout=180
            )

            # 6. Đọc kết quả test
            report_path = Path(temp_dir) / "test-report.xml"

            total = failures = errors = skipped = 0

            if report_path.exists():
                root = ET.parse(report_path).getroot()
                cases = root.findall(".//testcase")

                total = len(cases)
                failures = len(root.findall(".//failure"))
                errors = len(root.findall(".//error"))
                skipped = len(root.findall(".//skipped"))

            status = (
                "PASS" if test_result.returncode == 0
                else "FAIL"
            )

            return {
                "status": status,
                "pr_number": request.pr_number,
                "head_ref": request.head_ref,
                "head_sha": request.head_sha,
                "total": total,
                "passed": total - failures - errors - skipped,
                "failed": failures,
                "errors": errors,
                "skipped": skipped,
                "stdout": test_result.stdout[-12000:],
                "stderr": test_result.stderr[-4000:]
            }

        except subprocess.TimeoutExpired:
            raise HTTPException(
                status_code=408,
                detail="Testing process timed out"
            )

        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=str(exc)
            )