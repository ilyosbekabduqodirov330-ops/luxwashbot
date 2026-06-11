import telebot
from telebot import types
import os
from dotenv import load_dotenv
import random
import logging
import requests
import database

# Loglarni sozlash
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("logs/bot.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# .env faylidan o'zgaruvchilarni yuklash
load_dotenv()

BOT_TOKEN = os.getenv('BOT_TOKEN')
ADMIN_ID_STR = os.getenv('ADMIN_ID')
GROQ_API_KEY = os.getenv('GROQ_API_KEY')

if not BOT_TOKEN or not ADMIN_ID_STR or not GROQ_API_KEY:
    logger.error("BOT_TOKEN, ADMIN_ID yoki GROQ_API_KEY topilmadi!")
    exit()

ADMIN_ID = int(ADMIN_ID_STR)
bot = telebot.TeleBot(BOT_TOKEN)


# Ma'lumotlar bazasini yangilash
database.init_db()

# Mahsulotlar (AI ga context sifatida beriladi)
products_info = """
Bizning do'konimizda quyidagi mahsulotlar bor:
1. Gely Universal - 35 000 so'm.
2. Gely Black Brilliance - 50 000 so'm.
3. Gely Black Rubber - 40 000 so'm.
Manzilimiz: fargona shahar, bayram 75. mo'ljal 777 garage.
"""

# Foydalanuvchi holatlari
user_states = {}

def get_ai_response(user_id, message_text):
    system_prompt = f"""
    Siz "Luxwash Fergana" avtokosmetika do'konining yordamchisisiz. 
    Mijozlarga o'zbek tilida samimiy va professional javob bering.
    
    {products_info}
    
    Agar mijoz biror mahsulotni sotib olmoqchi ekanligini aytsa (masalan: "olmoqchiman", "buyurtma beraman", "zakaz"), 
    siz unga "Judayam yaxshi! Buyurtmani rasmiylashtirish uchun telefon raqamingizni yubora olasizmi?" deb ayting.
    Siz faqat shu do'kon haqida gapiring. Boshqa mavzularda qisqa va do'kon xizmatiga yo'naltiruvchi javob bering.
    """
    
    try:
        headers = {
            "Authorization": f"Bearer {GROQ_API_KEY}",
            "Content-Type": "application/json"
        }
        data = {
            "model": "llama-3.3-70b-versatile",
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": message_text}
            ],
            "temperature": 0.7,
            "max_tokens": 500
        }
        response = requests.post("https://api.groq.com/openai/v1/chat/completions", headers=headers, json=data, timeout=15)
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]
    except Exception as e:
        logger.error(f"AI xatoligi: {e}")
        return "Kechirasiz, tizimda vaqtinchalik xatolik. Birozdan so'ng qayta urinib ko'ring."

@bot.message_handler(commands=['start'])
def send_welcome(message):
    user_id = message.from_user.id
    username = message.from_user.username
    full_name = message.from_user.full_name
    
    database.save_user(user_id, username, full_name)
    
    welcome_text = (
        f"Assalomu alaykum, {full_name}! 👋\n\n"
        "Luxwash Fergana botiga xush kelibsiz. Bizda eng sifatli avtokosmetika mahsulotlari mavjud.\n"
        "Sizga qanday yordam bera olaman? Mahsulotlar haqida so'rashingiz mumkin."
    )
    
    # Asosiy menyu tugmalari
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add("🛍 Mahsulotlar", "📍 Manzilimiz")
    markup.add("📞 Biz bilan bog'lanish")
    
    bot.send_message(user_id, welcome_text, reply_markup=markup)
    user_states[user_id] = {"state": "NORMAL"}

@bot.message_handler(func=lambda message: message.text == "🛍 Mahsulotlar")
def show_products(message):
    bot.send_message(message.chat.id, products_info)

@bot.message_handler(func=lambda message: message.text == "📍 Manzilimiz")
def show_location(message):
    bot.send_message(message.chat.id, "Bizning manzil: fargona shahar, bayram 75. mo'ljal 777 garage. 📍")
    bot.send_location(message.chat.id, 40.405079, 71.778383)

@bot.message_handler(func=lambda message: message.text == "📞 Biz bilan bog'lanish")
def contact_us(message):
    bot.send_message(message.chat.id, "Biz bilan bog'lanish uchun: 77-0116100 📞")

@bot.message_handler(func=lambda message: True, content_types=['text'])
def handle_text(message):
    user_id = message.chat.id
    text = message.text
    
    # AI dan javob olish
    bot.send_chat_action(user_id, 'typing')
    response = get_ai_response(user_id, text)
    
    # Buyurtma berish istagini tekshirish (AI javobidan kelib chiqib)
    confirm_keywords = ["telefon raqamingizni", "nomer", "raqam", "buyurtma"]
    if any(word in response.lower() for word in confirm_keywords):
        markup = types.ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
        btn = types.KeyboardButton("📞 Telefon raqamni yuborish", request_contact=True)
        markup.add(btn)
        bot.send_message(user_id, response, reply_markup=markup)
        user_states[user_id] = {"state": "ASKING_PHONE", "last_response": response}
    else:
        bot.send_message(user_id, response)

@bot.message_handler(content_types=['contact'])
def handle_contact(message):
    user_id = message.chat.id
    contact = message.contact
    phone = contact.phone_number
    name = contact.first_name
    username = f"@{message.from_user.username}" if message.from_user.username else "Noma'lum"
    
    # Oxirgi qiziqqan mahsulotini taxmin qilish (ixtiyoriy)
    product = "Noma'lum mahsulot"
    
    # Bazaga saqlash
    database.save_order(user_id, username, name, phone, product)
    
    # Adminga xabar
    admin_msg = (
        f"🚀 **YANGI BUYURTMA!**\n\n"
        f"👤 Mijoz: {name}\n"
        f"📞 Tel: {phone}\n"
        f"🆔 Telegram: {username}\n"
        f"⏰ Vaqt: {message.date}"
    )
    
    try:
        bot.send_message(ADMIN_ID, admin_msg, parse_mode="Markdown")
    except Exception as e:
        logger.error(f"Admin xabar yuborishda xato: {e}")

    # Mijozga javob
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.add("🛍 Mahsulotlar", "📍 Manzilimiz")
    markup.add("📞 Biz bilan bog'lanish")
    
    bot.send_message(
        user_id, 
        "Rahmat! Ma'lumotlaringiz qabul qilindi. ✅\nTez orada xodimlarimiz siz bilan bog'lanishadi.",
        reply_markup=markup
    )
    user_states[user_id] = {"state": "NORMAL"}

import time
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler

class DummyHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-type', 'text/plain')
        self.end_headers()
        self.wfile.write(b"Luxwash Bot is running 24/7!")

def start_dummy_server():
    port = int(os.environ.get("PORT", 8000))
    server = HTTPServer(('0.0.0.0', port), DummyHandler)
    logger.info(f"Dummy web server started on port {port}")
    server.serve_forever()

if __name__ == '__main__':
    logger.info("Luxwash Fergana bot AI bilan ishga tushdi...")
    
    # Start dummy server in a separate thread
    server_thread = threading.Thread(target=start_dummy_server, daemon=True)
    server_thread.start()
    
    while True:
        try:
            bot.infinity_polling(timeout=20, long_polling_timeout=20)
        except Exception as e:
            logger.error(f"Polling xatosi: {e}")
            time.sleep(5)
