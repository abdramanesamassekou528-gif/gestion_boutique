from django.core.paginator import Paginator


def paginate(request, items, per_page=20):
    """Retourne (page, querystring) ; le querystring conserve les filtres sans « page »."""
    page = Paginator(items, per_page).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    encoded = params.urlencode()
    return page, (encoded + "&") if encoded else ""
