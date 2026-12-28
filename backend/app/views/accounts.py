from app.models import Tenant, User
from app.views.schemas import UserOut


def user_view(user: User, tenant: Tenant | None) -> UserOut:
    return UserOut(email=user.email, name=user.name, organisation=tenant.name if tenant else "")
