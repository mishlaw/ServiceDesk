from flask import render_template, request, redirect, url_for, flash
from models import db, User, ServiceCategory, Ticket, ExecutorCategory, TicketStatusHistory
from flask_login import login_user, logout_user, login_required, current_user
from datetime import datetime
from werkzeug.security import check_password_hash, generate_password_hash
from app import app
from utils import try_assign_pending_tickets
from datetime import datetime, timedelta
import os
from utils import reactivate_pending_tickets, reactivate_user_tickets, auto_assign_pending_tickets


@app.route('/create_ticket', methods=['GET', 'POST'])
@login_required
def create_ticket():
    # Любая роль может создавать
    categories = ServiceCategory.query.all()

    if request.method == 'POST':
        category_id = int(request.form['category_id'])
        title = request.form['title'].strip()
        description = request.form['description'].strip()

        if not title or not description:
            flash("Тема и описание обязательны", "danger")
            return render_template('create_ticket.html', categories=categories)

        category = ServiceCategory.query.get_or_404(category_id)

        # Проверка: категория недоступна?
        if not category.is_available:
            ticket = Ticket(
                user_id=current_user.id,
                category_id=category_id,
                title=title,
                description=description,
                status='on_hold',
                admin_comment="Категория временно недоступна, заявка станет активной через некоторое время..."
            )
            db.session.add(ticket)
            db.session.commit()
            flash("Заявка создана, но находится в ожидании — категория недоступна.", "warning")
            return redirect(url_for(f'{current_user.role}_dashboard'))

        executors = db.session.query(ExecutorCategory)\
            .join(User, ExecutorCategory.user_id == User.id)\
            .filter(
                ExecutorCategory.category_id == category_id,
                ExecutorCategory.is_available == True,
                User.role.in_(['executor', 'admin']),
                User.is_active == True
            )\
            .order_by(ExecutorCategory.last_assigned_at.asc())\
            .all()

        if not executors:
            ticket = Ticket(
                user_id=current_user.id,
                category_id=category_id,
                title=title,
                description=description,
                status='on_hold',
                admin_comment="Нет доступных исполнителей"
            )
            db.session.add(ticket)
            db.session.commit()
            flash("Заявка создана, но находится в ожидании — нет исполнителей.", "warning")
            return redirect(url_for(f'{current_user.role}_dashboard'))

        # Назначаем
        chosen = executors[0]
        ticket = Ticket(
            user_id=current_user.id,
            category_id=category_id,
            title=title,
            description=description,
            status='new',
            assigned_to=chosen.user_id
        )
        db.session.add(ticket)
        chosen.last_assigned_at = db.func.now()
        db.session.commit()

        flash("Заявка успешно создана и назначена!", "success")
        return redirect(url_for(f'{current_user.role}_dashboard'))

    return render_template('create_ticket.html', categories=categories)

@app.route('/ticket/<int:ticket_id>/start_work', methods=['POST'])
@login_required
def start_work(ticket_id):
    # Только исполнитель или админ может взять заявку
    if current_user.role not in ['executor', 'admin']:
        flash("Только исполнитель или админ может взять заявку в работу", "danger")
        return redirect(url_for(f'{current_user.role}_dashboard'))

    ticket = Ticket.query.get_or_404(ticket_id)

    # Проверка: назначен ли пользователь на эту заявку?
    if ticket.assigned_to != current_user.id:
        flash("Вы не назначены на эту заявку", "danger")
        return redirect(url_for(f'{current_user.role}_dashboard'))

    # Проверка: статус должен быть "new"
    if ticket.status != 'new':
        flash("Заявка уже в работе или завершена", "warning")
        return redirect(url_for(f'{current_user.role}_dashboard'))

    # Меняем статус
    ticket.status = 'in_progress'
    ticket.updated_at = db.func.now()
    db.session.commit()

    flash("Заявка взята в работу!", "success")
    return redirect(url_for(f'{current_user.role}_dashboard'))


@app.route('/')
def index():
    if current_user.is_authenticated:
        return redirect(url_for(f"{current_user.role}_dashboard"))
    return render_template('login.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        user = User.query.filter_by(username=username).first()
        if user and check_password_hash(user.password_hash, password):
            login_user(user)
            return redirect(url_for(f"{user.role}_dashboard"))
        else:
            flash("Неверный логин или пароль")
    return render_template('login.html')


@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))


@app.route('/user/dashboard')
@login_required
def user_dashboard():
    if current_user.role != 'user':
        flash("Доступ запрещён", "danger")
        return redirect(url_for('login'))
    
    # Только созданные им заявки
    my_tickets = Ticket.query.filter_by(user_id=current_user.id).order_by(Ticket.created_at.desc()).all()
    
    return render_template('user_dashboard.html', my_tickets=my_tickets)

@app.route('/executor/dashboard')
@login_required
def executor_dashboard():
    if current_user.role != 'executor':
        flash("Доступ запрещён", "danger")
        return redirect(url_for('login'))
    
    my_created = Ticket.query.filter_by(user_id=current_user.id).order_by(Ticket.created_at.desc()).all()

    assigned_to_me = Ticket.query.filter_by(assigned_to=current_user.id).order_by(Ticket.created_at.desc()).all()
    
    return render_template('executor_dashboard.html', my_created=my_created, assigned_to_me=assigned_to_me)

@app.route('/admin/dashboard')
@login_required
def admin_dashboard():
    if current_user.role != 'admin':
        flash("Доступ запрещён", "danger")
        return redirect(url_for('login'))
    
    my_created = Ticket.query.filter_by(user_id=current_user.id).order_by(Ticket.created_at.desc()).all()
    assigned_to_me = Ticket.query.filter_by(assigned_to=current_user.id).order_by(Ticket.created_at.desc()).all()
    
    return render_template('admin_dashboard.html', my_created=my_created, assigned_to_me=assigned_to_me)

@app.route('/admin/users')
@login_required
def admin_users():
    if current_user.role != 'admin':
        flash("Доступ запрещён", "danger")
        return redirect(url_for('login'))
    
    users = User.query.order_by(User.created_at.desc()).all()
    
    for user in users:
        if user.role in ['executor', 'admin']:
            user.service_names = [ec.category.name for ec in user.executor_categories if ec.category]
        else:
            user.service_names = []
    
    return render_template('admin_users.html', users=users)

@app.route('/admin/add_user', methods=['GET', 'POST'])
@login_required
def add_user():
    if current_user.role != 'admin':
        flash("Доступ запрещён", "danger")
        return redirect(url_for('login'))
    
    categories = ServiceCategory.query.all()  # Получаем все категории

    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password']
        email = request.form.get('email', '').strip()
        role = request.form['role']

        if not username or not password:
            flash("Логин и пароль обязательны", "danger")
            return render_template('admin_add_user.html', categories=categories)

        if User.query.filter_by(username=username).first():
            flash("Пользователь с таким логином уже существует", "danger")
            return render_template('admin_add_user.html', categories=categories)

        # Создаём пользователя
        new_user = User(
            full_name=request.form.get('full_name', '').strip(),
            username=username,
            password_hash=generate_password_hash(password),
            email=email,
            role=role,
            is_active=True
        )
        db.session.add(new_user)
        db.session.flush()  # Получаем new_user.id

        # Если роль — исполнитель или админ — привязываем категории
        if role in ['executor', 'admin']:
            selected_cats = request.form.getlist('categories')
            # При добавлении исполнителя в категорию
            for cat_id in selected_cats:
                exec_cat = ExecutorCategory(
                    user_id=new_user.id,
                    category_id=int(cat_id),
                    is_available=True,
                    last_assigned_at=datetime(1970, 1, 1) 
                )
                db.session.add(exec_cat)
        db.session.commit()
        flash(f"Пользователь {username} добавлен", "success")
        return redirect(url_for('admin_users'))

    return render_template('admin_add_user.html', categories=categories)

@app.route('/admin/user/<int:user_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_user(user_id):
    if current_user.role != 'admin':
        flash("Доступ запрещён", "danger")
        return redirect(url_for('login'))
    
    user = User.query.get_or_404(user_id)
    categories = ServiceCategory.query.all()

    if request.method == 'POST':
        user.full_name = request.form.get('full_name', '').strip()
        username = request.form['username'].strip()
        email = request.form['email'].strip()
        role = request.form['role']
        is_active = 'is_active' in request.form

        # Проверка уникальности логина
        existing = User.query.filter(User.username == username, User.id != user.id).first()
        if existing:
            flash("Пользователь с таким логином уже существует", "danger")
            return render_template('admin_edit_user.html', user=user, categories=categories)

        # Обновляем данные
        user.username = username
        user.email = email
        user.role = role
        user.is_active = is_active
        if user.is_active:
            reactivate_user_tickets(user.id)

        # Если роль — executor или admin, обрабатываем категории
        if role in ['executor', 'admin']:
            # Получаем выбранные категории из формы
            selected_cats = request.form.getlist('categories')
            # Удаляем старые связи
            ExecutorCategory.query.filter_by(user_id=user.id).delete()
            # Добавляем новые
            for cat_id in selected_cats:
                exec_cat = ExecutorCategory(
                    user_id=user.id,
                    category_id=int(cat_id),
                    is_available=True,
                    last_assigned_at=datetime(1970, 1, 1)
                )
                db.session.add(exec_cat)
        else:
            # Если обычный пользователь — удаляем все связи
            ExecutorCategory.query.filter_by(user_id=user.id).delete()

        db.session.commit()
        flash("Пользователь обновлён", "success")
        return redirect(url_for('admin_users'))

  
    user_categories = [ec.category_id for ec in user.executor_categories]
    return render_template('admin_edit_user.html', user=user, categories=categories, user_categories=user_categories)

# Исполнитель: список заявок
@app.route('/executor/tickets')
def executor_tickets():
    if current_user.role != 'executor':
        return "Доступ запрещён", 403

    tickets = Ticket.query.filter_by(assigned_to=current_user.id).all()
    return render_template('executor_tickets.html', tickets=tickets)

# Исполнитель: завершить заявку
@app.route('/ticket/<int:ticket_id>/complete')
def complete_ticket(ticket_id):
    ticket = Ticket.query.get_or_404(ticket_id)
    if ticket.assigned_to != current_user.id or current_user.role != 'executor':
        return "Доступ запрещён", 403

    ticket.status = 'completed'
    ticket.updated_at = datetime.utcnow()
    db.session.commit()
    flash("Заявка завершена!")
    return redirect(url_for('executor_tickets'))

# Админ: отложить заявку
@app.route('/admin/ticket/<int:ticket_id>/hold', methods=['POST'])
def admin_hold_ticket(ticket_id):
    if current_user.role != 'admin':
        return "Доступ запрещён", 403

    ticket = Ticket.query.get_or_404(ticket_id)
    reason = request.form.get('reason', '')
    ticket.status = 'on_hold'
    ticket.admin_comment = reason
    ticket.updated_at = datetime.utcnow()
    db.session.commit()
    flash("Заявка отложена.")
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/toggle_executor/<int:user_id>/<int:category_id>/<action>')
@login_required
def toggle_executor(user_id, category_id, action):
    if current_user.role != 'admin':
        return "Доступ запрещён", 403

    exec_link = ExecutorCategory.query.filter_by(
        user_id=user_id,
        category_id=category_id
    ).first_or_404()

    is_available = (action == 'enable')
    exec_link.is_available = is_available
    db.session.commit()
    if is_available:
        auto_assign_pending_tickets(user_id, category_id)
    if action == 'enable':
        reactivate_pending_tickets(category_id)
    

    return redirect(url_for('admin_dashboard'))

@app.route('/admin/toggle_category/<int:category_id>/<action>')
@login_required
def toggle_category(category_id, action):
    if current_user.role != 'admin':
        os.abort(403)

    category = ServiceCategory.query.get_or_404(category_id)
    category.is_available = (action == 'enable')
    db.session.commit()

    if action == 'enable':
        # Найти всех доступных исполнителей по категории
        executors = ExecutorCategory.query.filter_by(
            category_id=category_id,
            is_available=True
        ).all()
        for ec in executors:
            auto_assign_pending_tickets(ec.user_id, category_id)

    return redirect(url_for('admin_dashboard'))

@app.route('/ticket/<int:ticket_id>', methods=['GET', 'POST'])
@login_required
def view_ticket(ticket_id):
    ticket = Ticket.query.get_or_404(ticket_id)
    
    # Проверка доступа: создатель, исполнитель или админ
    if current_user.role != 'admin' and \
       current_user.id not in [ticket.user_id, ticket.assigned_to]:
        flash("Нет доступа к этой заявке", "danger")
        return redirect(url_for(f'{current_user.role}_dashboard'))

    if request.method == 'POST':
        new_status = request.form['status']
        comment = request.form.get('status_comment', '').strip()
        old_status = ticket.status
        allowed = False
        # Исполнитель может вернуть в работу из on_hold

        if ticket.status == 'new':
            if current_user.id == ticket.user_id:
                # Пользователь может закрыть
                allowed = (new_status == 'closed')
            elif current_user.role in ['executor', 'admin'] and current_user.id == ticket.assigned_to:
                # Исполнитель НЕ может закрывать!
                allowed = new_status in ['in_progress', 'on_hold']

        elif ticket.status == 'completed':
            if current_user.id == ticket.user_id:
                # Пользователь решает: закрыть или возобновить
                allowed = new_status in ['closed', 'reopened']

        elif ticket.status == 'in_progress':
            if current_user.role in ['executor', 'admin'] and current_user.id == ticket.assigned_to:
                allowed = new_status in ['completed', 'on_hold']

        elif ticket.status == 'on_hold':
            if current_user.role == 'admin':
                allowed = new_status in ['in_progress', 'closed']
            elif current_user.id == ticket.user_id:
                allowed = new_status == 'closed'
            elif current_user.role == 'executor' and current_user.id == ticket.assigned_to:
                allowed = new_status in ['in_progress']  # Только "Вернуть в работу"

        elif ticket.status == 'reopened':
            if current_user.role in ['executor', 'admin'] and current_user.id == ticket.assigned_to:
                allowed = new_status == 'in_progress'

        if not allowed:
            flash("Недопустимое действие", "danger")
            return redirect(url_for('view_ticket', ticket_id=ticket_id))

        print(f"Текущий статус: {ticket.status}")
        print(f"Новый статус: {new_status}")
        print(f"Роль: {current_user.role}")
        print(f"Allowed: {allowed}")

        history = TicketStatusHistory(
            ticket_id=ticket.id,
            old_status=old_status,  # сохраните до обновления
            new_status=new_status,
            changed_by=current_user.id,
            comment=comment
        )
        db.session.add(history)
        # Обновляем заявку
        ticket.status = new_status
        ticket.status_comment = comment
        ticket.updated_at = db.func.now()
        db.session.commit()

        flash("Статус заявки обновлён", "success")
        return redirect(url_for('view_ticket', ticket_id=ticket_id))

    return render_template('ticket_detail.html', ticket=ticket)

@app.route('/ticket/<int:ticket_id>/assign_to/<role>', methods=['POST'])
@login_required
def reassign_ticket(ticket_id, role):
    ticket = Ticket.query.get_or_404(ticket_id)
    comment = request.form.get('comment', '').strip()
    # Создаём запись в истории
    history_record = TicketStatusHistory(
        ticket_id=ticket.id,
        old_status=ticket.status,
        new_status=ticket.status,  # статус не меняется
        changed_by=current_user.id,
        comment=comment  # ← именно этот комментарий будет виден
    )
    db.session.add(history_record)
    db.session.commit()  
    # Проверка: только исполнитель или админ могут передавать
    if current_user.role not in ['executor', 'admin']:
        flash("Доступ запрещён", "danger")
        return redirect(url_for(f'{current_user.role}_dashboard'))

    # Исполнитель может передать только админу
    if current_user.role == 'executor' and role != 'admin':
        flash("Исполнитель может передать заявку только админу", "warning")
        return redirect(url_for('view_ticket', ticket_id=ticket_id))

    # Админ может передать только исполнителю
    if current_user.role == 'admin' and role != 'executor':
        flash("Админ может передать заявку только исполнителю", "warning")
        return redirect(url_for('view_ticket', ticket_id=ticket_id))

    new_assignee = None

    if role == 'admin':
        # Найти любого активного админа
        new_assignee = User.query.filter_by(role='admin', is_active=True).first()
    elif role == 'executor':
        # Найти исполнителя из КАТЕГОРИИ заявки
        new_assignee = db.session.query(User)\
            .join(ExecutorCategory, ExecutorCategory.user_id == User.id)\
            .filter(
                ExecutorCategory.category_id == ticket.category_id,
                ExecutorCategory.is_available == True,
                User.role == 'executor',
                User.is_active == True
            )\
            .order_by(ExecutorCategory.last_assigned_at.asc())\
            .first()

    if not new_assignee:
        flash(f"Нет доступных {'админов' if role == 'admin' else 'исполнителей'}", "danger")
        return redirect(url_for('view_ticket', ticket_id=ticket_id))

    # Передаём заявку
    ticket.assigned_to = new_assignee.id
    history = TicketStatusHistory(
    ticket_id=ticket.id,
    old_status=ticket.status,
    new_status=ticket.status,  # статус не меняется при передаче
    changed_by=current_user.id,
    comment=f"Передано {'админу' if role == 'admin' else 'исполнителю'}: {comment}"
    )
    db.session.add(history)
    ticket.updated_at = db.func.now()
    db.session.commit()

    flash(f"Заявка передана {'админу' if role == 'admin' else 'исполнителю'}", "success")
    return redirect(url_for('view_ticket', ticket_id=ticket_id))

@app.route('/admin/add_category', methods=['GET', 'POST'])
@login_required
def add_category():
    if current_user.role != 'admin':
        flash("Только админ может добавлять категории", "danger")
        return redirect(url_for('admin_dashboard'))
    
    # Получаем список ВСЕХ категорий для отображения
    categories = ServiceCategory.query.order_by(ServiceCategory.created_at.desc()).all()

    if request.method == 'POST':
        name = request.form['name'].strip()
        description = request.form.get('description', '').strip()
        
        if not name:
            flash("Название обязательно", "danger")
            return render_template('admin_add_category.html', categories=categories)
        
        if ServiceCategory.query.filter_by(name=name).first():
            flash("Категория с таким названием уже существует", "warning")
            return render_template('admin_add_category.html', categories=categories)
        
        category = ServiceCategory(name=name, description=description, is_available=True)
        db.session.add(category)
        db.session.commit()
        flash(f"Категория '{name}' добавлена", "success")
        return redirect(url_for('add_category'))  # остаёмся на той же странице

    return render_template('admin_add_category.html', categories=categories)

@app.route('/ticket/<int:ticket_id>/delete', methods=['POST'])
@login_required
def delete_ticket(ticket_id):
    ticket = Ticket.query.get_or_404(ticket_id)
    
    # Проверка: только создатель или админ может удалить
    if current_user.role != 'admin' and current_user.id != ticket.user_id:
        flash("Нет доступа к удалению", "danger")
        return redirect(url_for('view_ticket', ticket_id=ticket_id))
    
    db.session.delete(ticket)
    db.session.commit()
    flash("Заявка удалена", "success")
    return redirect(url_for(f'{current_user.role}_dashboard'))

@app.route('/admin/category/<int:category_id>/assign_pending', methods=['POST'])
@login_required
def assign_pending_tickets(category_id):
    if current_user.role != 'admin':
        flash("Только админ может назначать заявки", "danger")
        return redirect(url_for('admin_dashboard'))

    # Находим все отложенные заявки по категории
    pending = Ticket.query.filter_by(
        category_id=category_id,
        status='on_hold'
    ).all()

    if not pending:
        flash("Нет отложенных заявок по этой категории", "info")
        return redirect(url_for('admin_dashboard'))

    # Находим **первого доступного исполнителя** в категории
    executor = db.session.query(ExecutorCategory)\
        .join(User)\
        .filter(
            ExecutorCategory.category_id == category_id,
            ExecutorCategory.is_available == True,
            User.is_active == True,
            User.role.in_(['executor', 'admin'])
        )\
        .order_by(ExecutorCategory.last_assigned_at.asc())\
        .first()

    if not executor:
        flash("Нет доступных исполнителей в категории", "warning")
        return redirect(url_for('admin_dashboard'))

    # Назначаем ВСЕ отложенные заявки на этого исполнителя
    for ticket in pending:
        ticket.assigned_to = executor.user_id
        ticket.status = 'new'
        ticket.admin_comment = None

    # Обновляем время последнего назначения
    executor.last_assigned_at = db.func.now()
    db.session.commit()

    flash(f"Назначено {len(pending)} заявок на исполнителя {executor.user.username}", "success")
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/category/<int:category_id>/reactivate', methods=['POST'])
@login_required
def reactivate_category_tickets(category_id):
    if current_user.role != 'admin':
        os.abort(403)

    # Находим все отложенные заявки по категории
    pending = Ticket.query.filter_by(
        category_id=category_id,
        status='on_hold'
    ).all()

    if not pending:
        flash("Нет отложенных заявок по этой категории", "info")
        return redirect(url_for('add_category'))

    # Находим первого доступного исполнителя
    executor = db.session.query(ExecutorCategory)\
        .join(User)\
        .filter(
            ExecutorCategory.category_id == category_id,
            ExecutorCategory.is_available == True,
            User.is_active == True,
            User.role.in_(['executor', 'admin'])
        ).order_by(ExecutorCategory.last_assigned_at.asc()).first()

    if not executor:
        flash("Нет доступных исполнителей — заявки не назначены", "warning")
        return redirect(url_for('add_category'))

    # Назначаем ВСЕ заявки на этого исполнителя
    for ticket in pending:
        ticket.assigned_to = executor.user_id
        ticket.status = 'new'
        ticket.admin_comment = None

    executor.last_assigned_at = db.func.now()
    db.session.commit()

    flash(f"Актуализировано {len(pending)} заявок", "success")
    return redirect(url_for('add_category'))