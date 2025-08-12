# bot.py
import os
import logging
import threading
from dotenv import load_dotenv

from flask import Flask, request, jsonify
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes

import midtransclient
from database import SessionLocal, Product, Order

# --- Konfigurasi Awal ---
load_dotenv()
logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
MIDTRANS_SERVER_KEY = os.getenv("MIDTRANS_SERVER_KEY")
MIDTRANS_IS_PRODUCTION = os.getenv("MIDTRANS_IS_PRODUCTION", "False").lower() in ['true', '1', 't']
HOST_URL = "" # Akan diisi saat deployment

# Inisialisasi Klien Midtrans
snap = midtransclient.Snap(is_production=MIDTRANS_IS_PRODUCTION, server_key=MIDTRANS_SERVER_KEY)

# --- Logika Bot Telegram ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text("Selamat datang! Ketik /products untuk melihat produk kami.")

async def show_products(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    db = SessionLocal()
    try:
        products = db.query(Product).filter(Product.stock > 0).all()
        if not products:
            await update.message.reply_text("Maaf, semua produk sedang habis.")
            return

        message = "Berikut adalah produk yang tersedia:\n\n"
        keyboard = []
        for p in products:
            message += f"📦 **{p.name}**\n"
            message += f"   - Harga: Rp {p.price:,.0f}\n"
            message += f"   - Stok: {p.stock}\n"
            message += f"   - {p.description}\n\n"
            keyboard.append([InlineKeyboardButton(f"Beli {p.name} (Rp {p.price:,.0f})", callback_data=f"buy_{p.id}")])
        
        reply_markup = InlineKeyboardMarkup(keyboard)
        await update.message.reply_text(message, reply_markup=reply_markup, parse_mode='Markdown')
    finally:
        db.close()

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    action, product_id_str = query.data.split('_')
    product_id = int(product_id_str)

    db = SessionLocal()
    try:
        product = db.query(Product).filter(Product.id == product_id).first()
        if not product or product.stock <= 0:
            await query.edit_message_text("Maaf, produk ini sudah habis.")
            return

        order_id = f"ORDER-{product.id}-{update.effective_user.id}-{os.urandom(4).hex()}"
        
        # Buat pesanan di database dengan status 'pending'
        new_order = Order(id=order_id, user_id=update.effective_user.id, product_id=product.id, status='pending')
        db.add(new_order)
        db.commit()

        # Buat transaksi di Midtrans
        transaction_params = {
            "transaction_details": {"order_id": order_id, "gross_amount": int(product.price)},
            "item_details": [{"id": product.id, "price": int(product.price), "quantity": 1, "name": product.name}],
            "customer_details": {"first_name": update.effective_user.first_name, "email": f"{update.effective_user.id}@telegram.bot"},
            "callbacks": {"finish": f"{HOST_URL}/payment-success"} # URL Redirect (opsional)
        }
        
        transaction = snap.create_transaction(transaction_params)
        payment_url = transaction['redirect_url']

        keyboard = [[InlineKeyboardButton("Bayar Sekarang 💳", url=payment_url)]]
        await query.edit_message_text(f"Anda memilih: **{product.name}**.\nSilakan selesaikan pembayaran.", reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='Markdown')

    except Exception as e:
        logging.error(f"Error creating transaction: {e}")
        await query.edit_message_text("Maaf, terjadi kesalahan. Silakan coba lagi.")
    finally:
        db.close()

# --- Logika Webhook (Flask) untuk Notifikasi Midtrans ---
flask_app = Flask(__name__)

@flask_app.route('/webhook', methods=['POST'])
def midtrans_webhook():
    notification_data = request.json
    order_id = notification_data.get('order_id')
    transaction_status = notification_data.get('transaction_status')
    fraud_status = notification_data.get('fraud_status')
    
    # Verifikasi Signature Key (SANGAT PENTING di Produksi)
    # signature = hashlib.sha512(f"{order_id}{notification_data['status_code']}{notification_data['gross_amount']}{MIDTRANS_SERVER_KEY}".encode()).hexdigest()
    # if signature != notification_data.get('signature_key'):
    #     return jsonify({"status": "error", "message": "Invalid signature"}), 403

    if transaction_status == 'settlement' and fraud_status == 'accept':
        db = SessionLocal()
        try:
            order = db.query(Order).filter(Order.id == order_id).first()
            if order and order.status == 'pending':
                # Update status order
                order.status = 'paid'
                # Kurangi stok produk
                order.product.stock -= 1
                db.commit()
                
                # Kirim pesan konfirmasi ke user
                # Untuk production, buat antrian/mekanisme khusus untuk mengirim pesan dari webhook
                # Karena `bot` tidak tersedia langsung di scope ini.
                # Salah satu cara sederhana adalah membuat fungsi `send_message` di bot utama
                # yang bisa dipanggil dari sini jika arsitekturnya memungkinkan.
                logging.info(f"Payment successful for {order_id}. User: {order.user_id}")
                # Contoh: application.bot.send_message(chat_id=order.user_id, text=f"Pembayaran untuk {order_id} berhasil!")

        finally:
            db.close()
            
    return jsonify({"status": "ok"}), 200

# --- Fungsi Utama ---
def run_flask():
    flask_app.run(host="0.0.0.0", port=int(os.environ.get('PORT', 8080)))

def main() -> None:
    application = Application.builder().token(TELEGRAM_TOKEN).build()
    
    # Handlers
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("products", show_products))
    application.add_handler(CallbackQueryHandler(button_handler))

    # Jalankan Flask di thread terpisah
    flask_thread = threading.Thread(target=run_flask)
    flask_thread.daemon = True
    flask_thread.start()

    logging.info("Starting bot...")
   

if __name__ == "__main__":
    main()