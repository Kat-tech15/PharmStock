# inventory/context_processors.py
from .services import get_low_stock_medicines


def low_stock_alerts(request):
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated or not getattr(user, "pharmacy_id", None):
        return {"low_stock_medicines": [], "low_stock_count": 0}

    qs = get_low_stock_medicines(user.pharmacy)
    return {
        "low_stock_medicines": qs,
        "low_stock_count": qs.count(),
    }
