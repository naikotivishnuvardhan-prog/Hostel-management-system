from database import Base

from sqlalchemy import (
    Column,
    Integer,
    String,
    Date,
    DateTime,
    ForeignKey,
    Float
)

from sqlalchemy.orm import relationship

from datetime import datetime


class Room(Base):

    __tablename__ = "rooms"

    id = Column(Integer, primary_key=True, index=True)

    floor = Column(Integer, nullable=False)

    room_number = Column(Integer, unique=True, nullable=False)

    sharing = Column(Integer, nullable=False)

    capacity = Column(Integer, nullable=False)

    rent = Column(Float, nullable=False)

    residents = relationship(
        "Resident",
        back_populates="room"
    )


class Resident(Base):

    __tablename__ = "residents"

    id = Column(Integer, primary_key=True, index=True)

    name = Column(String, nullable=False)

    phone = Column(String, nullable=False)

    email = Column(String, nullable=False)

    join_date = Column(Date, nullable=False)

    room_id = Column(
        Integer,
        ForeignKey("rooms.id"),
        nullable=False
    )

    status = Column(String, default="Active")

    room = relationship(
        "Room",
        back_populates="residents"
    )

    payments = relationship(
        "Payment",
        back_populates="resident"
    )


class Payment(Base):

    __tablename__ = "payments"

    id = Column(Integer, primary_key=True, index=True)

    resident_id = Column(
        Integer,
        ForeignKey("residents.id"),
        nullable=False
    )

    amount = Column(Float, nullable=False)

    payment_month = Column(String, nullable=False)

    payment_date = Column(DateTime, nullable=True)

    status = Column(String, default="Pending")

    transaction_id = Column(String, nullable=True)

    created_at = Column(
        DateTime,
        default=datetime.now
    )

    resident = relationship(
        "Resident",
        back_populates="payments"
    )