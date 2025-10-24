import sqlite3
from flask import Flask, render_template, request, redirect, url_for, session, flash
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import pandas as pd
import io
import base64
from sklearn.ensemble import RandomForestRegressor
import numpy as np
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = 'your_secret_key_here'  # Needed for session management

DATABASE = 'database.db'

# ---------------- Database Utility ----------------
def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn

# ---------------- Dashboard Plots ----------------
def plot_emission_trends(activities):
    if len(activities) == 0:
        return None
    df = pd.DataFrame(activities)
    df['date'] = pd.to_datetime(df['date'])
    df = df.groupby('date')['carbon_emission'].sum().reset_index()
    plt.figure(figsize=(8,4))
    plt.plot(df['date'], df['carbon_emission'], marker='o', color='blue')
    plt.title('Carbon Emission Trend')
    plt.xlabel('Date')
    plt.ylabel('CO2 Emission (kg)')
    plt.tight_layout()
    buf = io.BytesIO()
    plt.savefig(buf, format='png')
    buf.seek(0)
    plot_data = base64.b64encode(buf.read()).decode('utf-8')
    plt.close()
    return plot_data

def plot_category_emissions(activities):
    if len(activities) == 0:
        return None
    df = pd.DataFrame(activities)
    cat_sum = df.groupby('activity_type')['carbon_emission'].sum()
    plt.figure(figsize=(8,4))
    cat_sum.plot(kind='bar', color='green')
    plt.title('Emissions by Category')
    plt.ylabel('CO2 Emission (kg)')
    plt.tight_layout()
    buf = io.BytesIO()
    plt.savefig(buf, format='png')
    buf.seek(0)
    plot_data = base64.b64encode(buf.read()).decode('utf-8')
    plt.close()
    return plot_data

def forecast_emission(activities):
    if len(activities) < 2:
        return None
    df = pd.DataFrame(activities)
    df['date'] = pd.to_datetime(df['date'])
    df = df.groupby('date')['carbon_emission'].sum().reset_index()
    df['days'] = (df['date'] - df['date'].min()).dt.days
    X = df[['days']]
    y = df['carbon_emission']
    model = RandomForestRegressor(n_estimators=100, random_state=42)
    model.fit(X, y)
    future_days = np.arange(df['days'].max()+1, df['days'].max()+31).reshape(-1,1)
    forecast = model.predict(future_days)
    plt.figure(figsize=(8,4))
    plt.plot(df['date'], y, marker='o', color='blue', label='Actual')
    future_dates = pd.date_range(df['date'].max()+pd.Timedelta(days=1), periods=30)
    plt.plot(future_dates, forecast, marker='x', color='red', linestyle='--', label='Forecast')
    plt.title('Carbon Emission Forecast (Next 30 Days)')
    plt.xlabel('Date')
    plt.ylabel('CO2 Emission (kg)')
    plt.legend()
    plt.tight_layout()
    buf = io.BytesIO()
    plt.savefig(buf, format='png')
    buf.seek(0)
    plot_data = base64.b64encode(buf.read()).decode('utf-8')
    plt.close()
    return plot_data

# ---------------- Authentication ----------------
@app.route('/')
def welcome():
    if 'user_id' in session:
        return redirect(url_for('home'))
    return render_template('welcome.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name = request.form['name']
        email = request.form['email']
        password = request.form['password']

        hashed_pwd = generate_password_hash(password)

        conn = get_db()
        try:
            conn.execute("INSERT INTO users (name, email, password) VALUES (?, ?, ?)", 
                         (name, email, hashed_pwd))
            conn.commit()
            flash("Registration successful! You can now login.", "success")
        except sqlite3.IntegrityError:
            flash("Email already exists. Try logging in.", "warning")
        conn.close()
        return redirect(url_for('login'))

    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']

        conn = get_db()
        user = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        conn.close()

        if user:
            if check_password_hash(user['password'], password):
                session['user_id'] = user['id']
                session['user_name'] = user['name']
                flash(f"Welcome back, {user['name']}!", "success")
                return redirect(url_for('home'))
            else:
                flash("Incorrect password. Please try again.", "danger")
        else:
            flash("Email not found. Please register first.", "warning")

    return render_template('login.html')


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('welcome'))

# ---------------- Home ----------------
@app.route('/home')
def home():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    return render_template('home.html', user_name=session['user_name'])

# ---------------- Dashboard ----------------
@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    conn = get_db()
    activities = conn.execute('SELECT * FROM activities').fetchall()
    activities = [dict(row) for row in activities]
    conn.close()
    trend_plot = plot_emission_trends(activities)
    category_plot = plot_category_emissions(activities)
    forecast_plot = forecast_emission(activities)
    return render_template('dashboard.html', trend_plot=trend_plot,
                           category_plot=category_plot, forecast_plot=forecast_plot)

# ---------------- Add Activity ----------------
@app.route('/add_activity', methods=['GET', 'POST'])
def add_activity():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    conn = get_db()
    users = conn.execute('SELECT * FROM users').fetchall()
    users = [dict(u) for u in users]
    activities_list = conn.execute('SELECT * FROM carbon_factors').fetchall()
    activities_list = [dict(a) for a in activities_list]
    if request.method == 'POST':
        user_id = request.form['user_id']
        activity_type = request.form['activity_type']
        activity_details = request.form['activity_details']
        quantity = float(request.form['quantity'])
        unit = request.form['unit']
        factor = conn.execute('SELECT emission_per_unit FROM carbon_factors WHERE subcategory=?',
                              (activity_type,)).fetchone()
        carbon_emission = quantity * factor['emission_per_unit'] if factor else 0
        conn.execute('INSERT INTO activities (user_id, activity_type, activity_details, quantity, unit, carbon_emission) VALUES (?,?,?,?,?,?)',
                     (user_id, activity_type, activity_details, quantity, unit, carbon_emission))
        conn.commit()
        conn.close()
        return redirect(url_for('dashboard'))
    conn.close()
    return render_template('add_activity.html', users=users, activities=activities_list)

# ---------------- Impact Simulator ----------------
@app.route('/impact_simulator', methods=['GET', 'POST'])
def impact_simulator():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    adjusted_plot = None
    if request.method == 'POST':
        transport = int(request.form['transportation'])/100
        energy = int(request.form['energy'])/100
        diet_household = int(request.form['diet'])/100
        conn = get_db()
        activities = conn.execute('SELECT * FROM activities').fetchall()
        activities = [dict(a) for a in activities]
        conn.close()
        if len(activities) > 0:
            df = pd.DataFrame(activities)
            df['adjusted'] = df.apply(lambda row: row['carbon_emission'] *
                                      (transport if 'transportation' in row['activity_type'] else
                                       energy if 'energy' in row['activity_type'] else diet_household), axis=1)
            df_group = df.groupby('activity_type')['adjusted'].sum()
            plt.figure(figsize=(8,4))
            df_group.plot(kind='bar', color='orange')
            plt.title('Simulated Carbon Emission After Reduction')
            plt.ylabel('CO2 Emission (kg)')
            plt.tight_layout()
            buf = io.BytesIO()
            plt.savefig(buf, format='png')
            buf.seek(0)
            adjusted_plot = base64.b64encode(buf.read()).decode('utf-8')
            plt.close()
    return render_template('impact_simulator.html', adjusted_plot=adjusted_plot)

if __name__ == '__main__':
    app.run(debug=True)
