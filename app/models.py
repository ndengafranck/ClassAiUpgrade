import datetime
import secrets
import enum

from sqlalchemy import (
    Column, Integer, String, ForeignKey, DateTime, Date, Text, Enum, Table, Boolean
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
    courses = relationship("Course", back_populates="instructor", cascade="all, delete-orphan",
                            foreign_keys="Course.instructor_id")


class Course(Base):
    """
    An instructor's teaching subject, e.g. "Software Engineering 1".
    A Course can have multiple Sections (ClassRoom) — e.g. different semesters,
    cohorts, or times of day — each with its own students and join code.
    """
    __tablename__ = "courses"

    id = Column(Integer, primary_key=True, index=True)
    org_id = Column(Integer, ForeignKey("organizations.id"), nullable=False)
    instructor_id = Column(Integer, ForeignKey("users.id"), nullable=False)

    title = Column(String, nullable=False)
    code = Column(String, default="")  # e.g. "CS101"
    description = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    instructor = relationship("User", back_populates="courses")
    sections = relationship("ClassRoom", back_populates="course", cascade="all, delete-orphan")


class ClassRoom(Base):
    """A specific section/offering of a Course — has its own schedule, students, and join code."""
    __tablename__ = "classrooms"

    id = Column(Integer, primary_key=True, index=True)
    org_id = Column(Integer, ForeignKey("organizations.id"), nullable=False)
    instructor_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    course_id = Column(Integer, ForeignKey("courses.id"), nullable=True)  # nullable for pre-existing rows

    name = Column(String, nullable=False)  # section label, e.g. "Section A" or "Fall 2026"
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
    instructor = relationship("User", foreign_keys=[instructor_id])
    course = relationship("Course", back_populates="sections")
    students = relationship("User", secondary=enrollments, back_populates="classrooms")
    assignments = relationship("Assignment", back_populates="classroom", cascade="all, delete-orphan")
    important_dates = relationship("ImportantDate", back_populates="classroom", cascade="all, delete-orphan")
    messages = relationship("ChatMessage", back_populates="classroom", cascade="all, delete-orphan")
    group_messages = relationship("GroupMessage", back_populates="classroom", cascade="all, delete-orphan")

    @property
    def display_name(self) -> str:
        """What students/instructors see: 'Course title — Section name' if it has a course, else just name."""
        if self.course:
            return f"{self.course.title} — {self.name}"
        return self.name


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


class GroupMessage(Base):
    """A message in a class's shared group chat, visible to the instructor and every enrolled student."""
    __tablename__ = "group_messages"

    id = Column(Integer, primary_key=True, index=True)
    classroom_id = Column(Integer, ForeignKey("classrooms.id"), nullable=False)
    sender_id = Column(Integer, ForeignKey("users.id"), nullable=True)  # null when is_ai=True
    is_ai = Column(Boolean, default=False, nullable=False)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    classroom = relationship("ClassRoom", back_populates="group_messages")
    sender = relationship("User")


class Feedback(Base):
    """Feedback submitted through the /feedback form. Always saved here even
    if the email send fails or isn't configured, so nothing gets lost."""
    __tablename__ = "feedback"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)  # null if submitted logged-out
    name = Column(String, default="")
    email = Column(String, default="")
    message = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    user = relationship("User")


class DirectMessage(Base):
    """A private message between two people who share a class -- reached by
    @-tagging someone in the group chat, which opens a one-on-one thread."""
    __tablename__ = "direct_messages"

    id = Column(Integer, primary_key=True, index=True)
    classroom_id = Column(Integer, ForeignKey("classrooms.id"), nullable=False)
    sender_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    recipient_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    content = Column(Text, nullable=False)
    is_read = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    classroom = relationship("ClassRoom")
    sender = relationship("User", foreign_keys=[sender_id])
    recipient = relationship("User", foreign_keys=[recipient_id])
