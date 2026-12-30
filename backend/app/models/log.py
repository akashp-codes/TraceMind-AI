
from sqlalchemy import CheckConstraint, Column, Integer, String, Text, DateTime, ForeignKey
from sqlalchemy.sql import func

from app.db.session import Base


class Log(Base):
    __tablename__ = "logs"
    __table_args__ = (
        CheckConstraint(
            "environment IN ('production', 'development', 'testing', 'unknown')",
            name="ck_logs_environment",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)

    application_id = Column(
        Integer,
        ForeignKey("applications.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    timestamp = Column(DateTime(timezone=True), nullable=True)
    level = Column(String(20), nullable=True, index=True)
    source = Column(String(255), nullable=True)
    message = Column(Text, nullable=False)
    environment = Column(
        String(20),
        nullable=False,
        server_default="unknown",
        default="unknown",
        index=True,
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )
