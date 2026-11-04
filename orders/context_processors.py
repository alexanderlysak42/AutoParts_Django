from .cart import Cart


def cart(request):
    return {'cart_count': lambda: Cart(request).count}
