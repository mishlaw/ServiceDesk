from flask import Flask
from models import db, User
from flask_login import LoginManager
from flask import Flask, request, redirect, url_for, flash, render_template
#from flask_sqlalchemy import SQLAlchemy

app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = 'postgresql://postgres:InnaArtemenko-super@localhost:5432/ServiceDesk'
app.config['SECRET_KEY'] = 'key_on_project'

db.init_app(app)

# Инициализация Flask-Login
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'  # маршрут, куда перенаправлять неавторизованных

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

from routes import * 



with app.app_context():
    db.create_all()

if __name__ == '__main__':
    app.run(debug=True)

