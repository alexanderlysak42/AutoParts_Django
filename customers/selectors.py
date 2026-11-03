from .models import Customer


def get_request_customer(request):
    user = request.user
    if not user.is_authenticated or user.is_staff:
        return None
    return Customer.objects.select_related('price_group').filter(user=user).first()
