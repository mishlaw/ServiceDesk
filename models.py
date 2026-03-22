from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
from sqlalchemy import Enum
from flask_login import UserMixin
from sqlalchemy import func

db = SQLAlchemy()

user_role_enum = Enum('user', 'executor', 'admin', name='user_role_enum')
ticket_status_enum = Enum('new', 'in_progress', 'on_hold', 'completed', 'closed', 'reopened', name='ticket_status_enum')


class User(db.Model, UserMixin):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(100))
    username = db.Column(db.String(50), unique=True, nullable=False)
    password_hash = db.Column(db.Text, nullable=False)
    email = db.Column(db.String(100))
    role = db.Column(user_role_enum, nullable=False, default='user')
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime(timezone=True), default=func.now())

class ServiceCategory(db.Model):
    __tablename__ = 'service_categories'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    description = db.Column(db.Text)
    is_available = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime(timezone=True), default=func.now())
  

class ExecutorCategory(db.Model):
    __tablename__ = 'executor_categories'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey('service_categories.id'), nullable=False)
    is_available = db.Column(db.Boolean, default=True)
    last_assigned_at = db.Column(db.DateTime(timezone=True))

    user = db.relationship('User', backref='executor_categories')
    category = db.relationship('ServiceCategory', backref='executors')

class Ticket(db.Model):
    __tablename__ = 'tickets'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey('service_categories.id'))
    title = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text, nullable=False)
    status = db.Column(ticket_status_enum, nullable=False, default='new')
    assigned_to = db.Column(db.Integer, db.ForeignKey('users.id'))
    admin_comment = db.Column(db.Text)
    user_reopen_comment = db.Column(db.Text)  # ← добавлено (если нужно возобновление)
    created_at = db.Column(db.DateTime(timezone=True), default=func.now())
    updated_at = db.Column(db.DateTime(timezone=True), default=func.now())
    closed_at = db.Column(db.DateTime(timezone=True))
    reopened_at = db.Column(db.DateTime(timezone=True))  # ← добавлено
    status_history = db.relationship('TicketStatusHistory', back_populates='ticket', order_by='TicketStatusHistory.changed_at')
    user = db.relationship('User', foreign_keys=[user_id], backref='tickets_created')
    assignee = db.relationship('User', foreign_keys=[assigned_to], backref='tickets_assigned')
    category = db.relationship('ServiceCategory', backref='tickets')

class TicketStatusHistory(db.Model):
    __tablename__ = 'ticket_status_history'
    id = db.Column(db.Integer, primary_key=True)
    ticket_id = db.Column(db.Integer, db.ForeignKey('tickets.id'), nullable=False)
    old_status = db.Column(ticket_status_enum)
    new_status = db.Column(ticket_status_enum)
    changed_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    changed_at = db.Column(db.DateTime(timezone=True), default=func.now())
    comment = db.Column(db.Text)

    ticket = db.relationship('Ticket', back_populates='status_history')
    changer = db.relationship('User', backref='status_changes')
