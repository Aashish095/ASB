from sqlalchemy import (
    Column, String, Integer, DateTime, JSON,
    Float, ForeignKey, Text, CHAR, Boolean
)

from datetime import datetime, timezone
import uuid

from sqlalchemy.orm import declarative_base
from app.db.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)



class ProcessRun(Base):
    __tablename__ = 'asb_run'

    run_id = Column(CHAR(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    document_name = Column(String(255), nullable=False)
    overall_status = Column(String(50), default='pending', nullable=False)
    pdf_s3_url = Column(Text, nullable=False)
    uploaded_at = Column(DateTime, default=utc_now, nullable=False)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    total_processing_time = Column(Float, nullable=True)
    reviewed = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=utc_now, nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)
    project_id = Column(CHAR(36),nullable=False)

    def __repr__(self):
        return f"<Process Run: {self.run_id} - {self.overall_status}>"

class ProcessStep(Base):
    __tablename__ = 'asb_process_step'

    step_id = Column(CHAR(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    run_id = Column(CHAR(36), ForeignKey('asb_run.run_id'), nullable=False)
    step_order = Column(Integer, nullable=False)
    process_name = Column(String(100), nullable=False)
    status = Column(String(50), default='pending', nullable=False)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    processing_time_ms = Column(Integer, nullable=True)

    error_message = Column(Text, nullable=True)
    error_trace = Column(Text, nullable=True)

    created_at = Column(DateTime, default=utc_now, nullable=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    def __repr__(self):
        return f"<Process Step: {self.step_id}, {self.process_name} and {self.status}>"

class StepData(Base):
    __tablename__ = 'asb_step_data'
    data_id = Column(CHAR(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    step_id = Column(CHAR(36), ForeignKey('asb_process_step.step_id'), nullable=False)
    run_id = Column(CHAR(36), ForeignKey('asb_run.run_id'), nullable=False)
    process_name = Column(String(100), nullable=True)
    
    input_text = Column(Text, nullable=True)
    payload_json = Column(JSON, nullable=False)
    model_name = Column(String(100), nullable=True)
    prompt_used = Column(Text, nullable=True)
    is_good_example = Column(Integer, nullable=True)
    corrected_output = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)
    
    def __repr__(self):
        return f'<Step data: {self.data_id} and {self.process_name}>'

class Scheme(Base):
    __tablename__ = 'asb_scheme'
    
    scheme_id = Column(CHAR(36), primary_key=True, default=lambda:str(uuid.uuid4()))
    run_id = Column(CHAR(36), ForeignKey('asb_run.run_id'), nullable=False, unique=True)
    scheme_json = Column(JSON, nullable=False)
    created_at = Column(DateTime, default=utc_now, nullable=False)  
    updated_at = Column(
        DateTime,
        default=utc_now,
        onupdate=utc_now,
        nullable=False
    )

    def __repr__(self):
        return f"<Scheme {self.scheme_id}>"


