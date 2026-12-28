from backend.jobs import JobStore
from backend.trace import build_execution_trace
from backend.schemas import AnalysisRequest, ImageInput


def test_build_execution_trace_has_safe_observable_steps():
    request = AnalysisRequest(
        query="What changed between these two dates?",
        images=[
            ImageInput(client_id="t1", modality="optical", acquisition_time="2025-01-01T00:00:00Z"),
            ImageInput(client_id="t2", modality="optical", acquisition_time="2025-06-01T00:00:00Z"),
        ],
    )
    trace = build_execution_trace(request, "change_vqa")
    assert trace
    assert trace[0].stage == "input_validation"
    assert all(event.safe_parameters for event in trace)
    assert all("secret" not in str(event.safe_parameters).lower() for event in trace)


def test_job_store_tracks_status_and_result():
    store = JobStore()
    job = store.create_job("job_0001", "accepted")
    assert job.status == "accepted"

    store.update_result("job_0001", {"task": "change_vqa", "answer": "changed area detected"})
    store.set_status("job_0001", "completed")
    stored = store.get("job_0001")
    assert stored.status == "completed"
    assert stored.result["task"] == "change_vqa"


def test_job_store_prunes_oldest_job_directory(tmp_path):
    store = JobStore(max_jobs=2)
    j1_dir = tmp_path / "job_1"
    (j1_dir / "artifacts").mkdir(parents=True)
    (j1_dir / "artifacts" / "overlay.png").write_bytes(b"png")
    j2_dir = tmp_path / "job_2"
    (j2_dir / "artifacts").mkdir(parents=True)
    j3_dir = tmp_path / "job_3"
    (j3_dir / "artifacts").mkdir(parents=True)

    store.create_job("job_1", artifact_dir=j1_dir / "artifacts")
    store.create_job("job_2", artifact_dir=j2_dir / "artifacts")
    store.create_job("job_3", artifact_dir=j3_dir / "artifacts")

    assert not j1_dir.exists()
    assert j2_dir.exists() and j3_dir.exists()
    assert len(store.list()) == 2
