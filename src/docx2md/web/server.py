import os
import json
import uuid
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path
from collections import deque
from typing import Optional, cast

import requests
from fastapi import FastAPI, UploadFile, File, HTTPException, Request
from pydantic import BaseModel
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from ..pipeline.run_pipeline import run_pipeline
from .paths import default_output_dir, sanitize_filename
from .uploads import is_supported_upload_suffix, resolve_upload_engine


ROOT_DIR = Path(__file__).resolve().parent
STATIC_DIR = ROOT_DIR / "static"
OUTPUT_ROOT = Path(os.getenv("DOCX2MD_OUTPUT_ROOT", "output"))
UPLOADS_DIR = OUTPUT_ROOT / "uploads"

PORT_START = 7860
PORT_END = 7870

# Job timeout in seconds (default 5 minutes)
JOB_TIMEOUT = int(os.getenv("DOCX2MD_TIMEOUT", "300"))


app = FastAPI()
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    detail = (
        exc.detail
        if isinstance(exc.detail, dict)
        else {"code": "INTERNAL", "message": str(exc.detail)}
    )
    return JSONResponse({"error": detail}, status_code=exc.status_code)


jobs = {}
job_queue = deque()
queue_lock = threading.Lock()


def _timestamp() -> str:
    return datetime.utcnow().strftime("%Y%m%d_%H%M%S")


def _default_output_dir(input_path: Path) -> Path:
    return default_output_dir(input_path, OUTPUT_ROOT)


def _validate_output_dir(input_path: Path, out_dir: Optional[str]) -> Path:
    base = input_path.parent.resolve()
    if not out_dir:
        return _default_output_dir(input_path)

    candidate = Path(out_dir)
    if not candidate.is_absolute():
        candidate = base / candidate
    candidate = candidate.resolve()

    if os.path.commonpath([str(base), str(candidate)]) != str(base):
        raise HTTPException(
            status_code=400,
            detail={"code": "INVALID_FILE", "message": "Invalid output directory"},
        )

    return candidate


def _update_job(job_id: str, **kwargs) -> None:
    with queue_lock:
        job = jobs.get(job_id)
        if job:
            job.update(kwargs)


def _progress_cb(job_id: str, stage: str, percent: int, message: str) -> None:
    job = jobs.get(job_id)
    if not job:
        return
    if job.get("cancel_requested"):
        raise RuntimeError("cancelled")

    # Check timeout
    start_time = job.get("start_time")
    if start_time:
        elapsed = time.time() - start_time
        if elapsed > JOB_TIMEOUT:
            raise RuntimeError(
                f"TIMEOUT: Job exceeded maximum runtime of {JOB_TIMEOUT} seconds"
            )

    _update_job(
        job_id,
        stage=stage,
        progress=percent,
        message=message,
        updated_at=datetime.utcnow().isoformat(),
    )


def _worker_loop() -> None:
    while True:
        job_id = None
        with queue_lock:
            if job_queue:
                job_id = job_queue.popleft()
        if not job_id:
            time.sleep(0.2)
            continue
        assert job_id is not None
        job_id_str = cast(str, job_id)

        job = jobs.get(job_id)
        if not job:
            continue

        output_dir = Path(str(job.get("output_dir", "")))
        # Record start time for timeout tracking
        job["start_time"] = time.time()
        _update_job(job_id, status="running", stage="S1", progress=0)

        try:
            result = run_pipeline(
                doc_path=Path(job["input_path"]),
                output_dir=output_dir,
                progress_cb=lambda s, p, m: _progress_cb(job_id_str, s, p, m),
            )
            _update_job(
                job_id,
                status="done",
                progress=100,
                stage="S4",
                engine=result.get("engine", job.get("engine")),
                pdf_mode=result.get("pdf_mode"),
                result=result,
            )
        except RuntimeError as exc:
            if str(exc) == "cancelled":
                _update_job(job_id, status="cancelled")
            else:
                error_msg = f"job_id={job_id_str} output_dir={output_dir} error={exc}"
                # Include more context for timeout errors
                if "TIMEOUT" in error_msg:
                    error_msg += f" (Limit: {JOB_TIMEOUT}s)"
                _update_job(job_id, status="failed", error=error_msg)
        except Exception as exc:  # noqa: BLE001
            # Capture full traceback for debugging
            tb = traceback.format_exc()
            error_msg = (
                f"job_id={job_id_str} output_dir={output_dir}\n"
                f"{type(exc).__name__}: {exc}\n\nTraceback:\n{tb}"
            )
            _update_job(job_id, status="failed", error=error_msg)
        finally:
            input_path_value = job.get("input_path", "")
            input_path = Path(str(input_path_value))
            if input_path.exists():
                try:
                    input_path.unlink()
                except OSError:
                    pass


@app.on_event("startup")
def _start_worker() -> None:
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    worker = threading.Thread(target=_worker_loop, daemon=True)
    worker.start()


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.post("/upload")
async def upload(
    file: UploadFile = File(...), out_dir: Optional[str] = None
) -> JSONResponse:
    filename = file.filename or "upload.docx"
    if not is_supported_upload_suffix(filename):
        raise HTTPException(
            status_code=400,
            detail={
                "code": "INVALID_FILE",
                "message": "Only .docx and .pdf files are supported",
            },
        )

    engine = resolve_upload_engine(filename)
    upload_path = UPLOADS_DIR / f"{uuid.uuid4().hex}_{filename}"
    content = await file.read()
    if len(content) > 50 * 1024 * 1024:
        raise HTTPException(
            status_code=400,
            detail={"code": "INVALID_FILE", "message": "File too large"},
        )
    upload_path.write_bytes(content)

    input_path = upload_path
    output_dir = _validate_output_dir(input_path, out_dir)

    job_id = uuid.uuid4().hex
    job = {
        "id": job_id,
        "status": "queued",
        "stage": "S1",
        "progress": 0,
        "input_path": str(input_path),
        "output_dir": str(output_dir),
        "engine": engine,
        "created_at": datetime.utcnow().isoformat(),
        "updated_at": datetime.utcnow().isoformat(),
        "message": "queued",
        "error": None,
        "cancel_requested": False,
    }

    with queue_lock:
        jobs[job_id] = job
        job_queue.append(job_id)

    return JSONResponse({"job_id": job_id, "status": "queued"})


@app.get("/jobs")
def list_jobs() -> JSONResponse:
    with queue_lock:
        return JSONResponse({"jobs": list(jobs.values())})


@app.get("/jobs/{job_id}")
def get_job(job_id: str) -> JSONResponse:
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Job not found"}
        )
    return JSONResponse(job)


@app.get("/progress/{job_id}")
def get_progress(job_id: str) -> JSONResponse:
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Job not found"}
        )
    return JSONResponse(
        {
            "stage": job.get("stage"),
            "percent": job.get("progress"),
            "message": job.get("message"),
        }
    )


@app.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str) -> JSONResponse:
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Job not found"}
        )
    if job.get("status") in ("done", "failed", "cancelled"):
        return JSONResponse({"status": job.get("status")})
    job["cancel_requested"] = True
    return JSONResponse({"status": "cancel_requested"})


def _load_json(path: Path) -> Optional[dict[str, object]]:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _load_risks(job: dict[str, object]) -> list[dict[str, object]]:
    output_dir_value = cast(str, job.get("output_dir", ""))
    output_dir = Path(output_dir_value) / "s3"
    restored_path = output_dir / "restored.md"
    lines = (
        restored_path.read_text(encoding="utf-8").splitlines()
        if restored_path.exists()
        else []
    )

    integrity = _load_json(output_dir / "integrity_report.json") or {"defects": []}
    review_list = _load_json(output_dir / "review_list.json") or {"review_entries": []}
    placeholder_status = _load_json(output_dir / "placeholder_status.json") or {}
    defects = integrity.get("defects", [])
    review_entries = review_list.get("review_entries", [])
    defects_list = defects if isinstance(defects, list) else []
    review_entries_list = review_entries if isinstance(review_entries, list) else []

    risks = []
    risk_id = 1

    def map_context(evidence: str) -> tuple[int, str, str, str]:
        if not lines:
            return 1, "", "", ""
        for idx, line in enumerate(lines):
            if evidence and evidence in line:
                before = lines[idx - 1] if idx > 0 else ""
                after = lines[idx + 1] if idx + 1 < len(lines) else ""
                return idx + 1, before, line, after
        # fallback
        return 1, "", lines[0] if lines else "", lines[1] if len(lines) > 1 else ""

    for defect in defects_list:
        evidence = defect.get("evidence", "") or defect.get("defect_code", "")
        line, before, center, after = map_context(evidence)
        risks.append(
            {
                "id": f"risk_{risk_id}",
                "source": "integrity",
                "severity": defect.get("severity", "hold"),
                "line": line,
                "context_before": before,
                "context_line": center,
                "context_after": after,
                "evidence": evidence,
            }
        )
        risk_id += 1

    for entry in review_entries_list:
        evidence = entry.get("context_summary", "")
        line, before, center, after = map_context(evidence)
        risks.append(
            {
                "id": f"risk_{risk_id}",
                "source": "review",
                "severity": "hold",
                "line": line,
                "context_before": before,
                "context_line": center,
                "context_after": after,
                "evidence": evidence,
            }
        )
        risk_id += 1

    if isinstance(placeholder_status, dict) and (
        placeholder_status.get("orphans") or placeholder_status.get("duplicates")
    ):
        evidence = "placeholder_anomaly"
        line, before, center, after = map_context(evidence)
        risks.append(
            {
                "id": f"risk_{risk_id}",
                "source": "placeholder",
                "severity": "fail",
                "line": line,
                "context_before": before,
                "context_line": center,
                "context_after": after,
                "evidence": evidence,
            }
        )

    return risks


@app.get("/results/{job_id}")
def get_results(job_id: str) -> JSONResponse:
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Job not found"}
        )

    output_dir = Path(str(job["output_dir"]))
    risks = _load_risks(job)
    integrity = _load_json(output_dir / "s3" / "integrity_report.json")
    review_list = _load_json(output_dir / "s3" / "review_list.json")

    # Load S5 quality report if available
    s5_quality_report = _load_json(output_dir / "s5" / "quality_report.json")
    s5_fixed_md = None
    s5_fixed_md_path = output_dir / "s5" / "fixed.md"
    if s5_fixed_md_path.exists():
        s5_fixed_md = str(s5_fixed_md_path)

    return JSONResponse(
        {
            "output_dir": str(output_dir),
            "engine": job.get("engine"),
            "pdf_mode": job.get("pdf_mode"),
            "outputs": {
                "final_md": str(output_dir / f"{output_dir.name}.md"),
                "restored_md": str(output_dir / "s3" / "restored.md"),
                "pictures_dir": str(output_dir / "picturs"),
                "integrity_report": str(output_dir / "s3" / "integrity_report.json"),
                "review_list": str(output_dir / "s3" / "review_list.json"),
                "final_dir": str(output_dir / "final"),
                "audit_report": str(output_dir / "_meta" / "audit.json"),
                # S5 outputs
                "s5_quality_report": str(output_dir / "s5" / "quality_report.json")
                if s5_quality_report
                else None,
                "s5_fixed_md": s5_fixed_md,
            },
            "risks": risks,
            "integrity_report": integrity,
            "review_list": review_list,
            # S5 quality report data
            "s5_quality_report": s5_quality_report,
        }
    )


class RepairRequest(BaseModel):
    job_id: str
    risk_ids: list[str] = []
    api_key: Optional[str] = None


@app.post("/repair")
def repair(request: RepairRequest) -> JSONResponse:
    job = jobs.get(request.job_id)
    if not job:
        raise HTTPException(
            status_code=404, detail={"code": "NOT_FOUND", "message": "Job not found"}
        )

    key = request.api_key or os.getenv("DEEPSEEK_API_KEY")
    base = os.getenv("DEEPSEEK_API_BASE", "https://api.deepseek.com/v1")
    if not key:
        raise HTTPException(
            status_code=400,
            detail={"code": "API_KEY_INVALID", "message": "Missing API key"},
        )

    risks = _load_risks(job)
    selected = (
        [r for r in risks if r["id"] in request.risk_ids] if request.risk_ids else risks
    )

    prompt = """You are a docx->markdown repair assistant.
Return suggestions only, do not apply changes. Provide replacement text or guidance per risk.
"""
    content = json.dumps(selected, ensure_ascii=False, indent=2)

    payload = {
        "model": "deepseek-chat",
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": content},
        ],
    }

    try:
        resp = requests.post(
            f"{base}/chat/completions",
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=30,
        )
        if resp.status_code == 401:
            raise HTTPException(
                status_code=401,
                detail={"code": "API_KEY_INVALID", "message": "Invalid API key"},
            )
        if resp.status_code == 429:
            raise HTTPException(
                status_code=429,
                detail={"code": "RATE_LIMIT", "message": "Rate limited"},
            )
        if not resp.ok:
            raise HTTPException(
                status_code=500,
                detail={"code": "INTERNAL", "message": "DeepSeek API error"},
            )
    except requests.Timeout:
        raise HTTPException(
            status_code=504,
            detail={"code": "RATE_LIMIT", "message": "DeepSeek timeout"},
        )

    data = resp.json()
    suggestions = data.get("choices", [{}])[0].get("message", {}).get("content", "")
    return JSONResponse({"suggestions": suggestions})
