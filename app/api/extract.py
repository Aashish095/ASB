from __future__ import annotations

from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException

from app.core.logging import logger
from app.core.redis_queue import get_queue
from app.db.database import AsyncSessionLocal
from app.db.models import ProcessRun, ProcessStep, Scheme, StepData
from app.schemas import ExtractRequest, ExtractResponse
from app.services.s3_pdf_downloader import S3PdfDownloader, S3UrlError

router = APIRouter()


@router.post("/extract", response_model=ExtractResponse)
async def queue_pdf_for_processing(
    request: ExtractRequest,
) -> ExtractResponse:
    """
    Queue PDF for processing
    
    Returns immediately without processing.
    Worker processes sequentially from Redis queue.
    ee-be polls status by querying PostgreSQL.
    """
    run_id = request.run_id
    pdf_s3_url = request.pdf_s3_url

    logger.info("Extract request: run_id=%s", run_id)
    logger.info("S3 URL: %s", pdf_s3_url)
    _PROCESS_STEPS = [
        (1, "document_upload"),
        (2, "rag_retrieval"),
        (3, "summarization"),
        (4, "criteria_extraction"),
        (5, "scheme_json_generation"),
    ]

    try:
        try:
            location = S3PdfDownloader().parse_url(pdf_s3_url)
        except S3UrlError as exc:
            logger.error("Invalid S3 link %s: %s", pdf_s3_url, exc)
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        document_name = request.document_name or _document_name_from_s3_key(location.key)

        async with AsyncSessionLocal() as session:
            existing_run = await session.get(ProcessRun, run_id)
            if existing_run is None:
                session.add(
                    ProcessRun(
                        run_id=run_id,
                        document_name=document_name,
                        pdf_s3_url=pdf_s3_url,
                        overall_status="queued",
                    )
                )
                for step_order, process_name in _PROCESS_STEPS:
                    session.add(
                        ProcessStep(
                            run_id=run_id,
                            step_order=step_order,
                            process_name=process_name,
                            status="pending",
                        )
                    )
            else:
                existing_run.document_name = document_name # type: ignore[assignment]
                existing_run.pdf_s3_url = pdf_s3_url  # type: ignore[assignment]
                existing_run.overall_status = "queued" # type: ignore[assignment]
                existing_run.started_at = None # type: ignore[assignment]
                existing_run.completed_at = None # type: ignore[assignment]
                existing_run.total_processing_time = None # type: ignore[assignment]

                await _reset_existing_run_outputs(session, run_id, _PROCESS_STEPS)
            await session.commit()

        # get queue jobs for redis
        queue = await get_queue()
        queue_length = await queue.enqueue_job(run_id, pdf_s3_url)

        logger.info("Job queued run_id=%s queue_length=%s", run_id, queue_length)

        return ExtractResponse(
            run_id=run_id,
            status="queued",
            message="PDF extraction job queued successfully",
            queue_length=queue_length,
            metadata={"bucket": location.bucket, "key": location.key},
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to queue job: %s", e)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to queue job: {e}",
        ) from e





def _document_name_from_s3_key(key: str) -> str:
    parsed = urlparse(key)
    path = parsed.path if parsed.path else key
    return path.rstrip("/").split("/")[-1] or "document.pdf"


async def _reset_existing_run_outputs(session, run_id: str, process_steps: list[tuple[int, str]]) -> None:
    from sqlalchemy import delete, select

    await session.execute(delete(StepData).where(StepData.run_id == run_id))
    await session.execute(delete(Scheme).where(Scheme.run_id == run_id))

    stmt = select(ProcessStep).where(ProcessStep.run_id == run_id)
    result = await session.execute(stmt)
    existing_steps = {step.step_order: step for step in result.scalars().all()}

    for step_order, process_name in process_steps:
        step = existing_steps.get(step_order)
        if step is None:
            session.add(
                ProcessStep(
                    run_id=run_id,
                    step_order=step_order,
                    process_name=process_name,
                    status="pending",
                )
            )
            continue

        step.process_name = process_name # type: ignore[assignment]
        step.status = "pending" # type: ignore[assignment]
        step.started_at = None # type: ignore[assignment]
        step.completed_at = None # type: ignore[assignment]
        step.processing_time_ms = None # type: ignore[assignment]
        step.error_message = None # type: ignore[assignment]
        step.error_trace = None # type: ignore[assignment]
