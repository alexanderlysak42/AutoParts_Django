from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVector
from django.db.models import Case, IntegerField, Q, Value, When

from catalog.models import Part

SEARCH_VECTOR = SearchVector('name', 'manufacturer', config='simple')


def search_parts(queryset, query):
    query = (query or '').strip()
    if not query:
        return queryset
    sku = Part.normalize_sku(query)
    search_query = SearchQuery(query, config='simple', search_type='websearch')
    condition = Q(search=search_query) | Q(name__icontains=query) | Q(manufacturer__iexact=query)
    sku_match = Value(0)
    if sku:
        condition |= Q(sku_normalized__startswith=sku)
        sku_match = Case(
            When(sku_normalized=sku, then=Value(2)),
            When(sku_normalized__startswith=sku, then=Value(1)),
            default=Value(0),
            output_field=IntegerField(),
        )
    return (
        queryset.annotate(search=SEARCH_VECTOR, rank=SearchRank(SEARCH_VECTOR, search_query), sku_match=sku_match)
        .filter(condition)
        .order_by('-sku_match', '-rank', 'name', 'pk')
    )
