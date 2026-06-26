import asyncio
import os
import tempfile
import traceback
from datetime import datetime, timezone
from typing import Any

from fastapi.encoders import jsonable_encoder
from app.core.logging import logger
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import AsyncSessionLocal, init_db, close_db
from app.db.models import ProcessRun, ProcessStep, StepData, Scheme
from app.core.redis_queue import get_queue, close_queue
from app.dependencies.services import get_container
from app.schemas import QueryRequest
from app.services.pdf_processor import PdfProcessor
from app.services.s3_pdf_downloader import S3PdfDownloader
from app.services.scheme_builder import transform_extracted_json


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)



def extract_pdf_to_json(temp_pdf_path: str) -> dict[str, Any]:
    processor = PdfProcessor()
    document_id = os.path.basename(temp_pdf_path)
    items = processor.extract_from_pdf(temp_pdf_path, document_id=document_id)
    text = "\n\n".join(item.english_text or item.original_text for item in items if item.english_text or item.original_text)
    return {"text": text, "items": jsonable_encoder(items)}


def retrieve_context(document_text: str) -> dict[str, Any]:
    if not document_text.strip():
        return {"chunks": []}
    try:
        container = get_container()
        request = QueryRequest(query=document_text[:1000], top_k=5)
        response = container.retriever.query(request)
        chunks = [item.model_dump() for item in response.results]
        return {"chunks": chunks}
    except Exception as exc:
        logger.warning("RAG retrieval failed, continuing without context: %s", exc)
        return {"chunks": [], "error": str(exc)}


def summarize_text(document_text: str, rag_results: dict[str, Any]) -> dict[str, str]:
    chunks = [
        chunk.get("english_text") or chunk.get("original_text") or ""
        for chunk in rag_results.get("chunks", [])
        if isinstance(chunk, dict)
    ]
    if not chunks and document_text.strip():
        chunks = [document_text[:4000]]

    try:
        container = get_container()
        summary = container.eligibility_refiner.refine_eligibility(
            chunks,
            "Extract scheme eligibility details from the provided text.",
        )
    except Exception as exc:
        logger.warning("Summarization failed, using source text excerpt: %s", exc)
        summary = document_text[:4000]

    return {"summary": summary}


def extract_criteria(summary: dict[str, str]) -> dict[str, Any]:
    summary_text = summary.get("summary", "")
    if not summary_text.strip():
        return {}

    try:
        container = get_container()
        return container.qwen_service.infer_extracted_json(
            "Extract scheme eligibility criteria",
            summary_text,
        )
    except Exception as exc:
        logger.warning("Criteria extraction failed, saving summary-only payload: %s", exc)
        return {
            "schemeName": "",
            "benefit": "",
            "department": "",
            "mtmTag": "",
            "nationalState": "",
            "documentsRequired": [],
            "description": summary_text[:500],
            "fields": [],
            "rules": [{"flag": "false"}],
        }


def generate_scheme_json(criteria: dict[str, Any], summary: dict[str, str]) -> dict[str, Any]:
    try:
        return transform_extracted_json(criteria)
    except Exception as exc:
        logger.warning("Scheme JSON transformation failed, saving raw criteria: %s", exc)
        fallback = dict(criteria or {})
        fallback["summary"] = summary.get("summary", "")
        return fallback



class PDFProcessingWorker:
    """Process PDF from the redis """

    def __init__(self):
        self.s3_downloader = S3PdfDownloader()
        self.processing = None
    
    async def start(self):
        """ start worker loop """
        logger.info("PDF Processing worker started ")
        self.processing = True

        try:
            await init_db()
            queue = await get_queue()
            while self.processing:
                try:
                    job = await queue.get_next_job(timeout=10)
                    if job:
                        run_id, pdf_s3_url = job
                        await self.process_pdf(run_id, pdf_s3_url)
                    else:
                        logger.debug("Queue empty, waiting the job")
                
                except Exception as e:
                    logger.error("Worker error: %s", e)
                    await asyncio.sleep(5)
        
        except Exception as e:
            logger.error("Worker startup failed %s", e)
            raise
        finally:
            await close_queue()
            await close_db()
            logger.info("PDF processing Worker stopped ")


    async def process_pdf(self, run_id: str, pdf_s3_url: str):
        """Process single PDF through 5-step pipeline"""
        
        logger.info(f"\n{'='*60}")
        logger.info(f"[{run_id}] 🚀 START PROCESSING")
        logger.info(f"[{run_id}] S3 URL: {pdf_s3_url}")
        logger.info(f"{'='*60}")
        
        temp_pdf_path = None
        run_start = _utc_now()
        
        try:
            async with AsyncSessionLocal() as session:
                await self._ensure_run_and_steps(session, run_id, pdf_s3_url)
                await session.commit()

                if await self._is_run_failed(session, run_id):
                    logger.info(f"[{run_id}] Run already failed, skipping queued job")
                    return

                # Mark run as started
                await self._update_run_status(
                    session, run_id, 'processing',
                    started_at=_utc_now()
                )
                
                # ===== STEP 1: DOCUMENT UPLOAD =====
                def download_and_extract_pdf() -> dict[str, Any]:
                    nonlocal temp_pdf_path
                    logger.info(f"[{run_id}] Downloading PDF from source...")
                    temp_pdf_path = self._download_pdf(pdf_s3_url)
                    return extract_pdf_to_json(temp_pdf_path)

                await self._process_step(
                    session, run_id, step_order=1,
                    process_name='document_upload',
                    process_func=download_and_extract_pdf,
                    model_name='pdf-extractor'
                )
                
                # ===== STEP 2: RAG RETRIEVAL =====
                # Get text from step 1
                text_data = await self._get_step_output(session, run_id, 1)
                document_text = text_data.get('text', '')
                
                rag_results = await self._process_step(
                    session, run_id, step_order=2,
                    process_name='rag_retrieval',
                    process_func=lambda: retrieve_context(document_text),
                    model_name='rag-retriever'
                )
                
                # ===== STEP 3: SUMMARIZATION =====
                summary = await self._process_step(
                    session, run_id, step_order=3,
                    process_name='summarization',
                    process_func=lambda: summarize_text(document_text, rag_results), # type: ignore
                    model_name='summarization-model'
                )
                
                # ===== STEP 4: CRITERIA EXTRACTION =====
                criteria = await self._process_step(
                    session, run_id, step_order=4,
                    process_name='criteria_extraction',
                    process_func=lambda: extract_criteria(summary), # type: ignore
                    model_name='qwen-3b'
                )
                
                # ===== STEP 5: SCHEME JSON GENERATION =====
                final_scheme = await self._process_step(
                    session, run_id, step_order=5,
                    process_name='scheme_json_generation',
                    process_func=lambda: generate_scheme_json(criteria, summary), # type: ignore
                    model_name='scheme-generator'
                )

                if await self._is_run_failed(session, run_id):
                    logger.info(f"[{run_id}] Run stopped before saving final scheme")
                    return
                
                # ===== ALL STEPS COMPLETE =====
                logger.info(f"[{run_id}] 🎉 ALL STEPS COMPLETED")
                
                # Save final scheme
                await self._save_scheme(session, run_id, final_scheme) # type: ignore
                
                # Mark run as success
                total_time = (_utc_now() - run_start).total_seconds()
                await self._update_run_status(
                    session, run_id, 'success',
                    completed_at=_utc_now(),
                    total_processing_time=total_time
                )
                
                await session.commit()
                logger.info(f"[{run_id}] ✓ Run marked as SUCCESS")
        
        except Exception as e:
            logger.error(f"[{run_id}] ❌ PROCESSING FAILED: {e}", exc_info=True)
            
            # Mark run as failed
            try:
                async with AsyncSessionLocal() as session:
                    await self._update_run_status(
                        session, run_id, 'failed',
                        completed_at=_utc_now()
                    )
                    await session.commit()
            except Exception as db_err:
                logger.error(f"[{run_id}] Failed to update run status: {db_err}")
        
        finally:
            # Cleanup temp file
            if temp_pdf_path:
                self._cleanup_temp_file(temp_pdf_path)
            
            logger.info(f"[{run_id}] ✓ Processing complete\n")
    
    async def _process_step(self, session: AsyncSession, run_id: str, 
                           step_order: int, process_name: str,
                           process_func, model_name: str = ''):
        """Execute single step with DB updates"""
        step_start = _utc_now()
        logger.info(f"[{run_id}] ▶️ STEP {step_order}: {process_name} starting")
        
        try:
            if await self._is_run_failed(session, run_id):
                logger.info(f"[{run_id}] Run stopped before step {step_order}, skipping")
                return None

            await self._update_step_status(
                session, run_id, step_order, 'in_progress',
                started_at=step_start,
                error_message=None,
                error_trace=None,
            )
            await session.commit()

            #excute processing
            result = process_func()
            if asyncio.iscoroutine(result):
                result = await result

            if await self._is_run_failed(session, run_id):
                logger.info(f"[{run_id}] Run stopped during step {step_order}, skipping result save")
                return None
            
            step_end = _utc_now()
            processing_time_ms = int((step_end - step_start).total_seconds() * 1000)

            await self._update_step_status(
                session, run_id, step_order, 'success',
                completed_at=step_end,
                processing_time_ms=processing_time_ms,
                error_message=None,
                error_trace=None,
            )
            
            # Save step output
            await self._save_step_data(
                session, run_id, step_order,
                process_name, result, model_name
            )

            await session.commit()
            logger.info(f"[{run_id}] ✅ STEP {step_order} SUCCESS ({processing_time_ms}ms)")
            
            return result
        
        except Exception as e:
            step_end = _utc_now()
            
            logger.error(f"[{run_id}] ❌ STEP {step_order} FAILED: {e}")
            
            # Mark as failed
            await self._update_step_status(
                session, run_id, step_order, 'failed',
                completed_at=step_end,
                processing_time_ms=int((step_end - step_start).total_seconds() * 1000),
                error_message=str(e),
                error_trace=traceback.format_exc(),
            )
            
            await session.commit()
            raise

    async def _update_run_status(self, session: AsyncSession, run_id: str,
                                status: str, **kwargs):
        run = await session.get(ProcessRun, run_id)
        if run:
            if getattr(run, "overall_status", None) == "failed" and status != "failed":
                return
            setattr(run, "overall_status", status)
            for key, value in kwargs.items():
                setattr(run, key, value)

    async def _is_run_failed(self, session: AsyncSession, run_id: str) -> bool:
        run = await session.get(ProcessRun, run_id)
        return bool(run and getattr(run, "overall_status", None) == "failed")

    async def _ensure_run_and_steps(self, session: AsyncSession, run_id: str, pdf_s3_url: str):
        run = await session.get(ProcessRun, run_id)
        if run is None:
            run = ProcessRun(
                run_id=run_id,
                document_name=os.path.basename(pdf_s3_url.rstrip("/")) or "document.pdf",
                pdf_s3_url=pdf_s3_url,
                overall_status="queued",
            )
            session.add(run)

        from sqlalchemy import select

        stmt = select(ProcessStep.step_order).where(ProcessStep.run_id == run_id)
        result = await session.execute(stmt)
        existing_orders = {row[0] for row in result.all()}
        for step_order, process_name in _PROCESS_STEPS:
            if step_order not in existing_orders:
                session.add(
                    ProcessStep(
                        run_id=run_id,
                        step_order=step_order,
                        process_name=process_name,
                        status="pending",
                    )
                )
                
    async def _update_step_status(self, session: AsyncSession, run_id: str,
                                 step_order: int, status: str, **kwargs):
        from sqlalchemy import select
        stmt = select(ProcessStep).where(
            (ProcessStep.run_id == run_id) &
            (ProcessStep.step_order == step_order)
        )
        result = await session.execute(stmt)
        step = result.scalar_one_or_none()
        if step:
            step.status = status # type: ignore[assignment]
            for key, value in kwargs.items():
                setattr(step, key, value)
    
    async def _save_step_data(self, session: AsyncSession, run_id: str,
                             step_order: int, process_name: str,
                             payload: dict, model_name: str = ''):
        """Save StepData record"""
        
        from sqlalchemy import select
        
        # Get step_id
        stmt = select(ProcessStep.step_id).where(
            (ProcessStep.run_id == run_id) &
            (ProcessStep.step_order == step_order)
        )
        
        result = await session.execute(stmt)
        step_id = result.scalar_one_or_none()
        
        if step_id:
            step_data = StepData(
                step_id=step_id,
                run_id=run_id,
                process_name=process_name,
                payload_json=jsonable_encoder(payload or {}),
                model_name=model_name
            )
            session.add(step_data)

    async def _save_scheme(self, session: AsyncSession, run_id: str,
                          scheme_json: dict):
        """Save final scheme"""
        
        from sqlalchemy import select

        stmt = select(Scheme).where(Scheme.run_id == run_id)
        result = await session.execute(stmt)
        scheme = result.scalar_one_or_none()

        if scheme:
            scheme.scheme_json = jsonable_encoder(scheme_json or {})
        else:
            session.add(
                Scheme(
                    run_id=run_id,
                    scheme_json=jsonable_encoder(scheme_json or {})
                )
            )
    
    async def _get_step_output(self, session: AsyncSession, run_id: str,
                              step_order: int) -> dict:
        """Get output from previous step"""
        
        from sqlalchemy import select
        
        stmt = select(StepData).join(
            ProcessStep,
            StepData.step_id == ProcessStep.step_id,
        ).where(
            (ProcessStep.run_id == run_id) &
            (ProcessStep.step_order == step_order)
        ).order_by(StepData.created_at.desc()).limit(1)
        
        result = await session.execute(stmt)
        step_data = result.scalar_one_or_none()
        
        return step_data.payload_json if step_data else {} # type: ignore[assignment]
    
    def stop(self):
        """Stop worker"""
        logger.info("⏹️ Stopping worker...")
        self.processing = False

    def _download_pdf(self, pdf_s3_url: str) -> str:
        import requests

        fd, temp_pdf_path = tempfile.mkstemp(suffix=".pdf")
        os.close(fd)
        logger.info("⏹️ pDF ...%s" , pdf_s3_url)
        try:
            # if pdf_s3_url.startswith(("http://", "https://")):
            #     response = requests.get(pdf_s3_url, stream=True, timeout=30)
            #     print("response ->", response)
            #     response.raise_for_status()
            #     with open(temp_pdf_path, "wb") as f:
            #         for chunk in response.iter_content(chunk_size=8192):
            #             if chunk:
            #                 f.write(chunk)
            # else:
            self.s3_downloader.download(pdf_s3_url, temp_pdf_path)
        except Exception:
            self._cleanup_temp_file(temp_pdf_path)
            raise

        return temp_pdf_path

    @staticmethod
    def _cleanup_temp_file(path: str) -> None:
        try:
            os.remove(path)
        except FileNotFoundError:
            return
        except OSError as exc:
            logger.warning("Failed to remove temp file %s: %s", path, exc)

_PROCESS_STEPS = [
    (1, "document_upload"),
    (2, "rag_retrieval"),
    (3, "summarization"),
    (4, "criteria_extraction"),
    (5, "scheme_json_generation"),
]


# Global worker instance
_worker = None

async def get_worker():
    """Get worker instance"""
    global _worker
    if _worker is None:
        _worker = PDFProcessingWorker()
    return _worker


async def run_worker():
    """Run worker (entry point)"""
    worker = await get_worker()
    await worker.start()


if __name__ == "__main__":
    asyncio.run(run_worker())
