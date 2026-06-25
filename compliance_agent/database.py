from sqlalchemy import create_engine, Column, String, Text, DateTime, Integer, JSON
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from datetime import datetime

DATABASE_URL = "sqlite:///./compliance.db"
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


class Document(Base):
    __tablename__ = "documents"

    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String, nullable=False)
    file_type = Column(String)
    country = Column(String, index=True)
    issuing_body = Column(String)
    document_type = Column(String, index=True)  # regulation, circular, guideline, etc.
    title = Column(String)
    issue_date = Column(String)      # stored as string for flexibility (YYYY-MM-DD or partial)
    effective_date = Column(String)
    expiry_date = Column(String)
    review_date = Column(String)
    industries = Column(JSON)        # list of applicable industries/sectors
    topics = Column(JSON)            # list of topics/keywords
    references = Column(JSON)        # list of referenced documents/standards
    summary = Column(Text)
    key_requirements = Column(JSON)  # list of key obligation strings
    raw_content = Column(Text)
    status = Column(String, default="pending")  # pending, processed, failed
    error_message = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


def init_db():
    Base.metadata.create_all(bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
