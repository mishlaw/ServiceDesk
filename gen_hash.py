from werkzeug.security import generate_password_hash

password = "admin"  # ← Пароль, который хотите использовать
hashed = generate_password_hash(password)
print("Хеш для базы данных:")
print(hashed)
