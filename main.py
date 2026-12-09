from fastapi import FastAPI, Request, Depends, Form, HTTPException
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles

from sqlalchemy.orm import Session
from sqlalchemy import func

from datetime import date, datetime
import calendar
import urllib.parse

from database import Base, engine
from dependencies import get_db
from models import Room, Resident, Payment


Base.metadata.create_all(bind=engine)

app = FastAPI(title="Hostel Management System")

templates = Jinja2Templates(directory="templates")

app.mount("/static", StaticFiles(directory="static"), name="static")


# --------------------------------------------------
# HOSTEL CONFIGURATION
# --------------------------------------------------

RENT_DETAILS = {
    5: 6000,
    4: 7000,
    3: 7500,
    2: 8000,
    1: 9500
}

ROOM_COUNTS = {
    5: 3,
    4: 3,
    3: 4,
    2: 3,
    1: 2
}

# Replace this with your actual UPI ID.
OWNER_UPI_ID = "123456@bank"


# --------------------------------------------------
# CREATE ROOMS AUTOMATICALLY
# --------------------------------------------------

@app.on_event("startup")
def create_hostel_rooms():

    db = next(get_db())

    try:
        if db.query(Room).count() == 0:

            for floor in range(1, 6):

                room_number = floor * 100

                for sharing, count in ROOM_COUNTS.items():

                    for _ in range(count):

                        room_number += 1

                        room = Room(
                            floor=floor,
                            room_number=room_number,
                            sharing=sharing,
                            capacity=sharing,
                            rent=RENT_DETAILS[sharing]
                        )

                        db.add(room)

            db.commit()

    finally:
        db.close()


# --------------------------------------------------
# HELPER FUNCTIONS
# --------------------------------------------------

def get_occupied_count(db, room_id):

    return db.query(Resident).filter(
        Resident.room_id == room_id,
        Resident.status == "Active"
    ).count()


def get_available_beds(db, room):

    occupied = get_occupied_count(db, room.id)

    return room.capacity - occupied


def get_next_due_date(join_date, today=None):

    today = today or date.today()

    if join_date > today:
        return join_date

    month = today.month
    year = today.year

    # Find the current month's anniversary.
    day = min(
        join_date.day,
        calendar.monthrange(year, month)[1]
    )

    due_date = date(year, month, day)

    if due_date < today:

        if month == 12:
            month = 1
            year += 1
        else:
            month += 1

        day = min(
            join_date.day,
            calendar.monthrange(year, month)[1]
        )

        due_date = date(year, month, day)

    return due_date


def get_payment_month(due_date):

    return due_date.strftime("%Y-%m")


# --------------------------------------------------
# HOME PAGE
# --------------------------------------------------

@app.get("/")
def home_page(request: Request, db: Session = Depends(get_db)):

    total_rooms = db.query(Room).count()

    total_students = db.query(Resident).filter(
        Resident.status == "Active"
    ).count()

    total_beds = db.query(func.sum(Room.capacity)).scalar() or 0

    available_beds = sum(
        get_available_beds(db, room)
        for room in db.query(Room).all()
    )

    return templates.TemplateResponse(
        request=request,
        name="home.html",
        context={
            "total_rooms": total_rooms,
            "total_students": total_students,
            "total_beds": total_beds,
            "available_beds": available_beds
        }
    )


# --------------------------------------------------
# DISPLAY ALL ROOMS
# --------------------------------------------------

@app.get("/rooms")
def rooms_page(request: Request, db: Session = Depends(get_db)):

    floors = {}

    for floor in range(1, 6):

        rooms = db.query(Room).filter(
            Room.floor == floor
        ).order_by(Room.room_number).all()

        floors[floor] = [
            {
                "room": room,
                "occupied": get_occupied_count(db, room.id),
                "available": get_available_beds(db, room)
            }
            for room in rooms
        ]

    return templates.TemplateResponse(
        request=request,
        name="owner.html",
        context={
            "floors": floors
        }
    )


# --------------------------------------------------
# STUDENT APPLICATION PAGE
# --------------------------------------------------


@app.get("/apply")
def apply_page(
    request: Request,
    floor: int = None,
    name: str = None,
    phone: str = None,
    email: str = None,
    join_date: date = None,
    db: Session = Depends(get_db)
):

    rooms = []

    if floor is not None:

        if floor not in range(1, 6):
            raise HTTPException(
                status_code=400,
                detail="Invalid floor selected"
            )

        floor_rooms = db.query(Room).filter(
            Room.floor == floor
        ).order_by(Room.room_number).all()

        rooms = [
            room for room in floor_rooms
            if get_available_beds(db, room) > 0
        ]

    return templates.TemplateResponse(
        request=request,
        name="apply.html",
        context={
            "rooms": rooms,
            "selected_floor": floor,
            "name": name or "",
            "phone": phone or "",
            "email": email or "",
            "join_date": join_date,
            "today": date.today().isoformat()
        }
    )

# --------------------------------------------------
# STUDENT REGISTRATION
# --------------------------------------------------

@app.post("/apply")
def apply_hostel(
    name: str = Form(...),
    phone: str = Form(...),
    email: str = Form(...),
    room_id: int = Form(...),
    join_date: date = Form(...),
    db: Session = Depends(get_db)
):

    if join_date > date.today():
        raise HTTPException(
            status_code=400,
            detail="Joining date cannot be in the future."
        )

    if not phone.isdigit() or len(phone) != 10:
        raise HTTPException(
            status_code=400,
            detail="Enter a valid 10-digit phone number."
        )

    existing = db.query(Resident).filter(
        Resident.phone == phone,
        Resident.status == "Active"
    ).first()

    if existing:
        raise HTTPException(
            status_code=400,
            detail="This phone number is already registered."
        )

    room = db.query(Room).filter(
        Room.id == room_id
    ).first()

    if room is None:
        raise HTTPException(
            status_code=404,
            detail="Room not found."
        )

    if get_available_beds(db, room) <= 0:
        raise HTTPException(
            status_code=400,
            detail="This room is already full."
        )

    resident = Resident(
        name=name.strip(),
        phone=phone,
        email=email.strip().lower(),
        room_id=room_id,
        join_date=join_date
    )

    db.add(resident)
    db.commit()

    return RedirectResponse(
        url="/member?phone=" + urllib.parse.quote(phone),
        status_code=303
    )


# --------------------------------------------------
# STUDENT DASHBOARD
# --------------------------------------------------

@app.get("/member")
def student_dashboard(
    request: Request,
    phone: str,
    db: Session = Depends(get_db)
):

    resident = db.query(Resident).filter(
        Resident.phone == phone,
        Resident.status == "Active"
    ).first()

    if resident is None:
        raise HTTPException(
            status_code=404,
            detail="Member not found."
        )

    due_date = get_next_due_date(resident.join_date)

    days_left = (due_date - date.today()).days

    payment_month = get_payment_month(due_date)

    payment = db.query(Payment).filter(
        Payment.resident_id == resident.id,
        Payment.payment_month == payment_month
    ).first()

    reminder = days_left <= 5 and days_left >= 0

    upi_link = (
        f"upi://pay?pa={OWNER_UPI_ID}"
        f"&pn=Hostel%20Owner"
        f"&am={resident.room.rent}"
        f"&cu=INR"
        f"&tn=Hostel%20Rent%20{payment_month}"
    )

    return templates.TemplateResponse(
        request=request,
        name="member.html",
        context={
            "resident": resident,
            "due_date": due_date,
            "days_left": days_left,
            "payment": payment,
            "reminder": reminder,
            "upi_link": upi_link,
            "payments": resident.payments
        }
    )


# --------------------------------------------------
# CREATE MONTHLY PAYMENT RECORD
# --------------------------------------------------

@app.post("/payment/create/{resident_id}")
def create_payment(
    resident_id: int,
    db: Session = Depends(get_db)
):

    resident = db.query(Resident).filter(
        Resident.id == resident_id,
        Resident.status == "Active"
    ).first()

    if resident is None:
        raise HTTPException(
            status_code=404,
            detail="Resident not found."
        )

    due_date = get_next_due_date(resident.join_date)
    payment_month = get_payment_month(due_date)

    existing = db.query(Payment).filter(
        Payment.resident_id == resident.id,
        Payment.payment_month == payment_month
    ).first()

    if not existing:

        payment = Payment(
            resident_id=resident.id,
            amount=resident.room.rent,
            payment_month=payment_month,
            status="Pending"
        )

        db.add(payment)
        db.commit()

    return RedirectResponse(
        url=f"/member?phone={resident.phone}",
        status_code=303
    )


# --------------------------------------------------
# OWNER DASHBOARD
# --------------------------------------------------

@app.get("/owner")
def owner_dashboard(
    request: Request,
    db: Session = Depends(get_db)
):

    residents = db.query(Resident).filter(
        Resident.status == "Active"
    ).all()

    reminders = []

    for resident in residents:

        due_date = get_next_due_date(resident.join_date)

        days_left = (due_date - date.today()).days

        if 0 <= days_left <= 5:

            payment = db.query(Payment).filter(
                Payment.resident_id == resident.id,
                Payment.payment_month == get_payment_month(due_date)
            ).first()

            if payment is None or payment.status != "Paid":

                reminders.append({
                    "resident": resident,
                    "due_date": due_date,
                    "days_left": days_left,
                    
                })

    payments = db.query(Payment).order_by(
        Payment.created_at.desc()
    ).all()

    paid_total = db.query(
        func.sum(Payment.amount)
    ).filter(
        Payment.status == "Paid"
    ).scalar() or 0

    pending_total = db.query(
        func.sum(Payment.amount)
    ).filter(
        Payment.status == "Pending"
    ).scalar() or 0

    return templates.TemplateResponse(
        request=request,
        name="owner.html",
        context={
            "dashboard": True,
            "residents": residents,
            "reminders": reminders,
            "payments": payments,
            "paid_total": paid_total,
            "pending_total": pending_total
        }
    )


# --------------------------------------------------
# OWNER MARKS PAYMENT AS PAID
# --------------------------------------------------

@app.post("/payment/paid/{payment_id}")
def mark_payment_paid(
    payment_id: int,
    transaction_id: str = Form(""),
    db: Session = Depends(get_db)
):

    payment = db.query(Payment).filter(
        Payment.id == payment_id
    ).first()

    if payment is None:
        raise HTTPException(
            status_code=404,
            detail="Payment not found."
        )

    if payment.status != "Paid":

        payment.status = "Paid"
        payment.payment_date = datetime.now()
        payment.transaction_id = transaction_id.strip() or None

        db.commit()

    return RedirectResponse(
        url="/owner",
        status_code=303
    )


# --------------------------------------------------
# PAYMENT HISTORY
# --------------------------------------------------

@app.get("/payments")
def payment_history(
    request: Request,
    db: Session = Depends(get_db)
):

    payments = db.query(Payment).order_by(
        Payment.created_at.desc()
    ).all()

    return templates.TemplateResponse(
        request=request,
        name="owner.html",
        context={
            "payment_history": True,
            "payments": payments
        }
    )














