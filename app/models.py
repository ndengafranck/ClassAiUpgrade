import datetime
import secrets
import enum

from sqlalchemy import (
    Column, Integer, String, ForeignKey, DateTime, Date, Text, Enum, Table
)
from sqlalchemy.orm import relationship

from .database import Base


def gen_join_code():
    return secrets.token_hex(3).upper()  # e.g. "A1B2C3"


class Role(str, enum.Enum):
    ADMIN = "admin"          # owns the org, manages everything
    INSTRUCTOR = "instructor"  # manages their own classes
    STUDENT = "student"      # can ask questions in classes they joined


# many-to-many: students <-> classes
enrollments = Table(
    "enrollments",
    Base.metadata,
    Column("user_id", Integer, ForeignKey("users.id"), primary_key=True),
    Column("classroom_id", Integer, ForeignKey("classrooms.id"), primary_key=True),
)


class Organization(Base):
    __tablename__ = "organizations"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    users = relationship("User", back_populates="organization", cascade="all, delete-orphan")
    classrooms = relationship("ClassRoom", back_populates="organization", cascade="all, delete-orphan")


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    org_id = Column(Integer, ForeignKey("organizations.id"), nullable=False)
    name = Column(String, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    password_hash = Column(String, nullable=False)
    role = Column(Enum(Role), default=Role.STUDENT, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    organization = relationship("Organization", back_populates="users")
    classrooms = relationship("ClassRoom", secondary=enrollments, back_populates="students")


class ClassRoom(Base):
    __tablename__ = "classrooms"

    id = Column(Integer, primary_key=True, index=True)
    org_id = Column(Integer, ForeignKey("organizations.id"), nullable=False)
    instructor_id = Column(Integer, ForeignKey("users.id"), nullable=False)

    name = Column(String, nullable=False)
    hod_name = Column(String, default="")
    delegate_name = Column(String, default="")
    schedule = Column(String, default="")
    location = Column(String, default="")
    syllabus_link = Column(String, default="")
    office_hours = Column(String, default="")
    contact_email = Column(String, default="")
    required_materials = Column(Text, default="")  # newline separated

    join_code = Column(String, unique=True, index=True, default=gen_join_code)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    organization = relationship("Organization", back_populates="classrooms")
    instructor = relationship("User")
    students = relationship("User", secondary=enrollments, back_populates="classrooms")
    assignments = relationship("Assignment", back_populates="classroom", cascade="all, delete-orphan")
    important_dates = relationship("ImportantDate", back_populates="classroom", cascade="all, delete-orphan")
    messages = relationship("ChatMessage", back_populates="classroom", cascade="all, delete-orphan")


class Assignment(Base):
    __tablename__ = "assignments"

    id = Column(Integer, primary_key=True, index=True)
    classroom_id = Column(Integer, ForeignKey("classrooms.id"), nullable=False)
    name = Column(String, nullable=False)
    due_date = Column(Date, nullable=True)

    classroom = relationship("ClassRoom", back_populates="assignments")


class ImportantDate(Base):
    __tablename__ = "important_dates"

    id = Column(Integer, primary_key=True, index=True)
    classroom_id = Column(Integer, ForeignKey("classrooms.id"), nullable=False)
    description = Column(String, nullable=False)
    date = Column(Date, nullable=True)

    classroom = relationship("ClassRoom", back_populates="important_dates")


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True, index=True)
    classroom_id = Column(Integer, ForeignKey("classrooms.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    role = Column(String, nullable=False)  # "user" or "assistant"
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    classroom = relationship("ClassRoom", back_populates="messages")
    user = relationship("User")
