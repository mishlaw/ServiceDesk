from models import Ticket, ExecutorCategory, ServiceCategory, db, User

def try_assign_pending_tickets(category_id):
    """
    Пытается автоматически назначить отложенные заявки по категории.
    Возвращает количество успешно назначенных заявок.
    """
    # Найти все отложенные заявки по категории
    pending_tickets = Ticket.query.filter_by(
        category_id=category_id,
        status='on_hold'
    ).all()

    assigned_count = 0

    for ticket in pending_tickets:
        # Проверить, что категория доступна
        category = ServiceCategory.query.get(ticket.category_id)
        if not category or not category.is_available:
            continue

        # Найти доступных исполнителей
        executors = ExecutorCategory.query.filter_by(
            category_id=category_id,
            is_available=True
        ).order_by(ExecutorCategory.last_assigned_at.asc()).all()

        if not executors:
            continue

        # Назначить первого
        chosen = executors[0]
        ticket.status = 'new'
        ticket.assigned_to = chosen.user_id
        ticket.admin_comment = None  # Очистить комментарий
        chosen.last_assigned_at = db.func.now()
        assigned_count += 1

    if assigned_count > 0:
        db.session.commit()

    return assigned_count

def reactivate_pending_tickets(category_id):
    """Перевести все отложенные заявки по категории в статус 'new'."""
    pending = Ticket.query.filter_by(
        category_id=category_id,
        status='on_hold'
    ).all()

    for ticket in pending:
        # Проверяем: есть ли хотя бы один доступный исполнитель?
        executors = ExecutorCategory.query.filter_by(
            category_id=category_id,
            is_available=True
        ).join(User).filter(User.role.in_(['executor', 'admin'])).first()

        if executors:
            ticket.status = 'new'
            ticket.admin_comment = None  # или "Категория снова активна"

    db.session.commit()

def reactivate_user_tickets(user_id):
    """Восстановить отложенные заявки, назначенные на пользователя."""
    pending = Ticket.query.filter_by(
        assigned_to=user_id,
        status='on_hold'
    ).all()

    for ticket in pending:
        # Проверяем: категория доступна И пользователь активен И исполнитель доступен
        category_ok = ticket.category and ticket.category.is_available
        user_ok = ticket.assignee and ticket.assignee.is_active
        exec_ok = ExecutorCategory.query.filter_by(
            user_id=user_id,
            category_id=ticket.category_id,
            is_available=True
        ).first()

        if category_ok and user_ok and exec_ok:
            ticket.status = 'new'
            ticket.admin_comment = None

    db.session.commit()

def auto_assign_pending_tickets(user_id, category_id):
    """
    Назначает отложенные заявки по категории на указанного исполнителя.
    Вызывается при включении исполнителя.
    """
    # Находим отложенные заявки по категории
    pending_tickets = Ticket.query.filter_by(
        category_id=category_id,
        status='on_hold'
    ).all()

    for ticket in pending_tickets:
        # Проверяем: категория доступна?
        if not ticket.category or not ticket.category.is_available:
            continue

        # Проверяем: исполнитель доступен в этой категории?
        exec_link = ExecutorCategory.query.filter_by(
            user_id=user_id,
            category_id=category_id,
            is_available=True
        ).first()
        if not exec_link:
            continue

        # Назначаем заявку на этого исполнителя
        ticket.assigned_to = user_id
        ticket.status = 'new'
        ticket.admin_comment = None  # или "Исполнитель снова доступен"

        # Обновляем время последнего назначения
        exec_link.last_assigned_at = db.func.now()

    # Сохраняем все изменения
    if pending_tickets:
        db.session.commit()