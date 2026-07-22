"""
支付宝配置
"""
import os

BASE_DIR = os.path.dirname(__file__)
APP_ID = '9021000165686267'

# 读取密钥文件内容
with open(os.path.join(BASE_DIR, 'keys', 'app_private_key.pem'), 'r') as f:
    APP_PRIVATE_KEY_STRING = f.read()

with open(os.path.join(BASE_DIR, 'keys', 'alipay_public_key.pem'), 'r') as f:
    ALIPAY_PUBLIC_KEY_STRING = f.read()

# 初始化支付宝 SDK
from alipay import AliPay as AliPaySDK

alipay = AliPaySDK(
    appid=APP_ID,
    app_notify_url=None,
    app_private_key_string=APP_PRIVATE_KEY_STRING,
    alipay_public_key_string=ALIPAY_PUBLIC_KEY_STRING,
    sign_type='RSA2',
    debug=True
)

GATEWAY = 'https://openapi.alipaydev.com/gateway.do'
NOTIFY_URL = 'https://icky-federal-ambitious.ngrok-free.dev/pay/callback'
RETURN_URL = 'https://icky-federal-ambitious.ngrok-free.dev/static/orders.html'
