from sqlalchemy import select, func
from app.models.models import AuditLog
from app.core.errors import AppError

def audit(db, actor_user_id, action, entity_type, entity_id, details=''):
    db.add(AuditLog(actor_user_id=actor_user_id, action=action, entity_type=entity_type, entity_id=str(entity_id), details=details))

def paginate(query, db, page:int, page_size:int):
    page=max(1,page); page_size=max(1,min(100,page_size))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    items = db.execute(query.offset((page-1)*page_size).limit(page_size)).scalars().all()
    return items, {'page':page,'page_size':page_size,'total':int(total or 0)}
