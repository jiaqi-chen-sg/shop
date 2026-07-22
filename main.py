# 商城项目后端
# 这是我的商城项目
from fastapi import FastAPI, Depends, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel
from fastapi import UploadFile, File, Request
from jose import JWTError, jwt
from passlib.context import CryptContext
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from database import SessionLocal, User, Product, Cart, Order, OrderItem
from cache import get_product_list, set_product_list, clear_product_cache
from alipay_config import alipay, GATEWAY, NOTIFY_URL, RETURN_URL

app = FastAPI()
pwd_context = CryptContext(schemes=['bcrypt'])
SECRET_KEY = 'my-secret-key-2024'
ALGORITHM = 'HS256'

app.mount('/static', StaticFiles(directory='static'), name='static')
app.mount('/uploads', StaticFiles(directory='static/uploads'), name='uploads')
oauth2_scheme = OAuth2PasswordBearer(tokenUrl='/login')

# 数据库会话依赖
def get_session():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# 从 JWT 解析用户
def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_session)):
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user = db.query(User).filter(User.id == payload['user_id']).first()
        if not user:
            raise HTTPException(401, detail='用户不存在')
        return user
    except JWTError:
        raise HTTPException(401, detail='令牌无效或已过期')

def is_admin(user: User = Depends(get_current_user)):
    if user.role != 'admin':
        raise HTTPException(403, detail='需要管理员权限')
    return user

class UserRegister(BaseModel):
    username: str
    password: str

class UserLogin(BaseModel):
    username: str
    password: str

class ProductSchema(BaseModel):
    name: str
    price: float
    stock: int = 0
    image: str = ''
    category: str = '其他'

class CartItem(BaseModel):
    product_id: int
    quantity: int = 1

# ====== 注册 ======
@app.post('/register')
def register(user: UserRegister, db: Session = Depends(get_session)):
    if db.query(User).filter(User.username == user.username).first():
        raise HTTPException(400, detail='用户名已存在')
    hashed = pwd_context.hash(user.password)
    db.add(User(username=user.username, password=hashed))
    db.commit()
    return {'message': '注册成功'}

# ====== 登录 ======
@app.post('/login')
def login(user: UserLogin, db: Session = Depends(get_session)):
    db_user = db.query(User).filter(User.username == user.username).first()
    if not db_user or not pwd_context.verify(user.password, db_user.password):
        raise HTTPException(401, detail='用户名或密码错误')
    token = jwt.encode({
        'user_id': db_user.id,
        'username': db_user.username,
        'exp': datetime.utcnow() + timedelta(days=7)
    }, SECRET_KEY, algorithm=ALGORITHM)
    return {'token': token, 'username': db_user.username}

# ====== 验证令牌 ======
@app.get('/verify')
def verify(user: User = Depends(get_current_user)):
    return {'user_id': user.id, 'username': user.username, 'role': user.role}

@app.get('/products')
def list_products(
    keyword: str = '',
    category: str = '',
    db: Session = Depends(get_session)
):
    # 先从缓存查（不带搜索条件时用缓存）
    if not keyword and not category:
        cached = get_product_list()
        if cached:
            return {'products': cached, 'from_cache': True}
    # 查询数据库
    query = db.query(Product)
    if keyword:
        query = query.filter(Product.name.contains(keyword))
    if category:
        query = query.filter(Product.category == category)
    products = query.order_by(Product.id.desc()).all()
    data = [{
        'id': p.id, 'name': p.name, 'price': p.price,
        'stock': p.stock, 'image': p.image, 'category': p.category
    } for p in products]
    # 不带搜索条件时写入缓存
    if not keyword and not category:
        set_product_list(data)
    return {'products': data}

# ====== 上架商品（管理员） ======
@app.post('/products')
def create_product(product: ProductSchema, admin: User = Depends(is_admin), db: Session = Depends(get_session)):
    db.add(Product(name=product.name, price=product.price, stock=product.stock, image=product.image, category=product.category))
    db.commit()
    clear_product_cache()
    return {'message': '添加成功'}

    return {'message': '添加成功'}

# ====== 补货（管理员） ======
@app.put('/products/{product_id}/stock')
def restock_product(product_id: int, amount: int, admin: User = Depends(is_admin), db: Session = Depends(get_session)):
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(404, detail='商品不存在')
    product.stock += amount
    db.commit()
    return {'message': f'补货成功，当前库存: {product.stock}', 'stock': product.stock}

# ====== 下架减库存（管理员） ======


@app.delete('/products/{product_id}')
def delete_product(product_id: int, admin: User = Depends(is_admin), db: Session = Depends(get_session)):
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(404, detail='商品不存在')
    db.delete(product)
    db.commit()
    clear_product_cache()
    return {'message': '已彻底删除'}
@app.put('/products/{product_id}/reduce')
def reduce_stock(product_id: int, amount: int, admin: User = Depends(is_admin), db: Session = Depends(get_session)):
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(404, detail='商品不存在')
    if amount > product.stock:
        raise HTTPException(400, detail=f'库存不足，当前库存: {product.stock}')
    product.stock -= amount
    db.commit()
    return {'message': f'已下架 {amount} 个，当前库存: {product.stock}', 'stock': product.stock}

# ====== 加入购物车 ======
@app.post('/cart')
def add_to_cart(item: CartItem, user: User = Depends(get_current_user), db: Session = Depends(get_session)):
    product = db.query(Product).filter(Product.id == item.product_id).first()
    if not product:
        raise HTTPException(404, detail='商品不存在')
    if item.quantity > product.stock:
        raise HTTPException(400, detail=f'库存不足（剩余 {product.stock}）')

    exist = db.query(Cart).filter(Cart.user_id == user.id, Cart.product_id == item.product_id).first()
    if exist:
        exist.quantity += item.quantity
    else:
        db.add(Cart(user_id=user.id, product_id=item.product_id, quantity=item.quantity))
    
    product.stock -= item.quantity
    db.commit()
    clear_product_cache()
    return {'message': '已加入购物车'}

# ====== 查看购物车 ======
@app.get('/cart')
def get_cart(user: User = Depends(get_current_user), db: Session = Depends(get_session)):
    items = db.query(Cart, Product).join(Product, Cart.product_id == Product.id).filter(Cart.user_id == user.id).all()
    return {'items': [{'id': c.id, 'product_id': c.product_id, 'quantity': c.quantity, 'name': p.name, 'price': p.price} for c, p in items]}

# ====== 删除购物车项 ======
@app.delete('/cart/{item_id}')
def delete_cart_item(item_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_session)):
    item = db.query(Cart).filter(Cart.id == item_id, Cart.user_id == user.id).first()
    if item:
        product = db.query(Product).filter(Product.id == item.product_id).first()
        if product:
            product.stock += item.quantity
        db.delete(item)
        db.commit()
        clear_product_cache()
    return {'message': '已删除'}

# ====== 下单 ======
@app.post('/orders')
def create_order(user: User = Depends(get_current_user), db: Session = Depends(get_session)):
    cart_items = db.query(Cart, Product).join(Product, Cart.product_id == Product.id).filter(Cart.user_id == user.id).all()
    if not cart_items:
        raise HTTPException(400, detail='购物车为空')

    total = sum(p.price * c.quantity for c, p in cart_items)
    order = Order(user_id=user.id, total_price=total)
    db.add(order)
    db.flush()

    for c, p in cart_items:
        db.add(OrderItem(order_id=order.id, product_id=p.id, name=p.name, price=p.price, quantity=c.quantity))
        db.delete(c)

    db.commit()
    return {'message': '下单成功', 'order_id': order.id, 'total': total}

# ====== 查看订单 ======
@app.get('/orders')
def get_orders(user: User = Depends(get_current_user), db: Session = Depends(get_session)):
    orders = db.query(Order).filter(Order.user_id == user.id).order_by(Order.id.desc()).all()
    result = []
    for order in orders:
        items = db.query(OrderItem).filter(OrderItem.order_id == order.id).all()
        result.append({
            'id': order.id,
            'total_price': order.total_price,
            'status': order.status,
            'created_at': str(order.created_at),
            'items': [{'name': i.name, 'price': i.price, 'quantity': i.quantity} for i in items]
        })
    return {'orders': result}

# ====== 退货 ======


@app.post('/orders/{order_id}/pay')
def pay_order(order_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_session)):
    order = db.query(Order).filter(Order.id == order_id, Order.user_id == user.id).first()
    if not order:
        raise HTTPException(404, detail='订单不存在')
    if order.status != 'pending':
        raise HTTPException(400, detail='该订单不能支付')

    # 生成支付宝支付链接
    order_string = alipay.api_alipay_trade_page_pay(
        out_trade_no=str(order.id),
        total_amount=str(order.total_price),
        subject='商城订单',
        return_url=RETURN_URL,
        notify_url=NOTIFY_URL
    )
    pay_url = f'{GATEWAY}?{order_string}'
    return {'pay_url': pay_url, 'order_id': order.id, 'total': order.total_price}


@app.post('/pay/callback')
async def alipay_callback(request: Request, db: Session = Depends(get_session)):
    form = await request.form()
    data = dict(form)
    signature = data.pop('sign', None)
    if not signature:
        raise HTTPException(400, detail='缺少签名')

    success = alipay.verify(data, signature)
    if success and data.get('trade_status') == 'TRADE_SUCCESS':
        order_id = int(data['out_trade_no'])
        order = db.query(Order).filter(Order.id == order_id).first()
        if order:
            order.status = 'paid'
            db.commit()
            clear_product_cache()
        return 'success'
    raise HTTPException(400, detail='支付验证失败')@app.post('/orders/{order_id}/return')
def return_order(order_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_session)):
    order = db.query(Order).filter(Order.id == order_id, Order.user_id == user.id).first()
    if not order:
        raise HTTPException(404, detail='订单不存在')
    if order.status == 'returned':
        raise HTTPException(400, detail='已退货的订单不能再次退货')

    items = db.query(OrderItem).filter(OrderItem.order_id == order.id).all()
    for item in items:
        product = db.query(Product).filter(Product.id == item.product_id).first()
        if product:
            product.stock += item.quantity

    order.status = 'returned'
    db.commit()
    clear_product_cache()
    return {'message': '退货成功'}


import os, uuid

@app.post('/upload')
def upload_file(file: UploadFile = File(...)):
    # 生成唯一文件名
    ext = file.filename.split('.')[-1] if '.' in file.filename else 'jpg'
    filename = f"{uuid.uuid4().hex}.{ext}"
    filepath = f"static/uploads/{filename}"
    
    with open(filepath, 'wb') as f:
        f.write(file.file.read())
    
    return {'url': f"/uploads/{filename}"}