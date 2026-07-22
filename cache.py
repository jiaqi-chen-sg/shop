from redis import Redis
import json

cache = Redis(host='localhost', port=6379, decode_responses=True)

def get_product_list():
    cached = cache.get('product_list')
    if cached:
        return json.loads(cached)
    return None

def set_product_list(products):
    cache.setex('product_list', 60, json.dumps(products))

def clear_product_cache():
    cache.delete('product_list')
