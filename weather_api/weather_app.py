#!/usr/bin/env python3
"""
Weather Data Logger System
Author: Antigravity Codebase Assistant
Description: Retrieves weather details from WeatherAPI.com, logs to MySQL database, 
             and provides a feature-rich interactive console interface with user
             registration and secure login.
"""

import os
import sys
import json
import datetime
import hashlib

# Graceful import check for dependencies
try:
    import requests
    import mysql.connector
    from mysql.connector import Error
except ImportError as e:
    print("\n" + "="*60)
    print(" [ERROR] Missing required dependencies.")
    print(f" Missing module: {e.name}")
    print(" Please install them by running:")
    print("   pip install requests mysql-connector-python")
    print("="*60 + "\n")
    sys.exit(1)

CONFIG_FILE = "weather_config.json"




def load_config():
    """
    Loads configuration from environment variables or a local JSON file.
    """
    # Try environment variables first
    config = {
        "api_key": os.getenv("WEATHER_API_KEY"),
        "db_host": os.getenv("DB_HOST"),
        "db_user": os.getenv("DB_USER"),
        "db_password": os.getenv("DB_PASSWORD"),
        "db_port": os.getenv("DB_PORT")
    }
    
    # If all variables are found, use them
    if all(config.values()):
        return config

    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r") as f:
                file_config = json.load(f)
                # Merge with file config for missing environment keys
                for key in config:
                    if not config[key]:
                        config[key] = file_config.get(key)
        except Exception as e:
            print(f"[Warning] Failed to read {CONFIG_FILE}: {e}")
            
    return config


def save_config(config):
    """
    Saves configuration to a local JSON file.
    """
    try:
        with open(CONFIG_FILE, "w") as f:
            json.dump(config, f, indent=4)
        print(f"[Info] Configuration saved to {CONFIG_FILE}")
        return True
    except Exception as e:
        print(f"[Error] Failed to save configuration: {e}")
        return False


def setup_interactive_config():
    """
    Interactively prompts the user for credentials if not already set.
    """
    config = load_config()
    
    needs_setup = False
    if not config.get("api_key"):
        needs_setup = True
        print("\n--- WeatherAPI.com Setup ---")
        print("Please obtain an API key from https://www.weatherapi.com/")
        api_key = input("Enter WeatherAPI Key: ").strip()
        config["api_key"] = api_key

    if not config.get("db_host"):
        needs_setup = True
        print("\n--- MySQL Database Setup ---")
        config["db_host"] = input("Enter MySQL Host [default: localhost]: ").strip() or "localhost"
        config["db_user"] = input("Enter MySQL User [default: root]: ").strip() or "root"
        config["db_password"] = input("Enter MySQL Password: ").strip()
        config["db_port"] = input("Enter MySQL Port [default: 3306]: ").strip() or "3306"

    if needs_setup:
        save_config(config)
        # Create a gitignore to make sure we don't commit credentials
        if not os.path.exists(".gitignore"):
            try:
                with open(".gitignore", "w") as gitignore:
                    gitignore.write(f"{CONFIG_FILE}\nweather_history.txt\n__pycache__/\n")
            except Exception:
                pass
    return config




def get_db_connection(config, use_db=True):
    """
    Establishes a connection to the MySQL server.
    """
    try:
        return mysql.connector.connect(
            host=config.get("db_host", "localhost"),
            user=config.get("db_user", "root"),
            password=config.get("db_password", ""),
            port=int(config.get("db_port", 3306)),
            database="weather_db" if use_db else None
        )
    except Error as e:
        raise e


def init_database(config):
    """
    Initializes the database and tables, creating them if they do not exist.
    Performs automatic migrations for previous databases.
    """
    conn = None
    try:
        # Step 1: Connect to server without database to create weather_db
        conn = get_db_connection(config, use_db=False)
        cursor = conn.cursor()
        cursor.execute("CREATE DATABASE IF NOT EXISTS weather_db")
        cursor.close()
        conn.close()

        # Step 2: Connect to weather_db to create users and weather_reports tables
        conn = get_db_connection(config, use_db=True)
        cursor = conn.cursor()
        
        # Create users table
        create_users_query = """
        CREATE TABLE IF NOT EXISTS users (
            id INT AUTO_INCREMENT PRIMARY KEY,
            username VARCHAR(50) UNIQUE NOT NULL,
            password VARCHAR(256) NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
        cursor.execute(create_users_query)
        
        # Create weather_reports table
        create_reports_query = """
        CREATE TABLE IF NOT EXISTS weather_reports (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT,
            city VARCHAR(100) NOT NULL,
            country VARCHAR(100) NOT NULL,
            temperature DECIMAL(5,2) NOT NULL,
            humidity INT NOT NULL,
            wind_speed DECIMAL(5,2) NOT NULL,
            `condition` VARCHAR(100) NOT NULL,
            search_date DATE NOT NULL,
            search_time TIME NOT NULL,
            feels_like DECIMAL(5,2) NOT NULL,
            pressure DECIMAL(6,2) NOT NULL,
            visibility DECIMAL(5,2) NOT NULL,
            uv_index DECIMAL(3,1) NOT NULL,
            raw_response TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """
        cursor.execute(create_reports_query)
        conn.commit()
        
        # Migration: Check if user_id column exists (for backwards compatibility)
        cursor.execute("SHOW COLUMNS FROM weather_reports LIKE 'user_id'")
        if not cursor.fetchone():
            print("\n[Migration] Modifying 'weather_reports' table to support multi-user history...")
            cursor.execute("ALTER TABLE weather_reports ADD COLUMN user_id INT")
            cursor.execute("ALTER TABLE weather_reports ADD CONSTRAINT fk_user_reports FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE")
            conn.commit()
            print("[Migration] Column 'user_id' and foreign key created successfully.")

        cursor.close()
        conn.close()
        return True
    except Error as err:
        print(f"\n[ERROR] Database Connection/Setup failed: {err}")
        print("Please verify that your MySQL server is running and the credentials are correct.")
        return False


# ==========================================
# 2. Authentication Logic Functions
# ==========================================

def register_user(config):
    """
    Guides the user to register a new account.
    """
    print("\n" + "="*40)
    print("            USER REGISTRATION")
    print("="*40)
    username = input("Enter new username: ").strip()
    if not username:
        print("[Error] Username cannot be empty.")
        return False
        
    password = input("Enter new password: ").strip()
    if not password:
        print("[Error] Password cannot be empty.")
        return False

    # Password hashing using SHA-256
    hashed_password = hashlib.sha256(password.encode()).hexdigest()

    try:
        conn = get_db_connection(config, use_db=True)
        cursor = conn.cursor()
        
        # Check if username already exists
        cursor.execute("SELECT id FROM users WHERE username = %s", (username,))
        if cursor.fetchone():
            print(f"[Error] Username '{username}' is already taken. Please choose another.")
            cursor.close()
            conn.close()
            return False
            
        # Insert user
        cursor.execute(
            "INSERT INTO users (username, password) VALUES (%s, %s)",
            (username, hashed_password)
        )
        conn.commit()
        print(f"\n[Success] Registration successful! You can now log in as '{username}'.")
        cursor.close()
        conn.close()
        return True
    except Error as e:
        print(f"[Error] Failed to register: {e}")
        return False


def login_user(config):
    """
    Validates user credentials against the database.
    Returns (user_id, username) if successful, or None otherwise.
    """
    print("\n" + "="*40)
    print("               USER LOGIN")
    print("="*40)
    username = input("Enter username: ").strip()
    password = input("Enter password: ").strip()
    
    if not username or not password:
        print("[Error] Username and password cannot be empty.")
        return None

    # Hashing entered password
    hashed_password = hashlib.sha256(password.encode()).hexdigest()

    try:
        conn = get_db_connection(config, use_db=True)
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, username FROM users WHERE username = %s AND password = %s",
            (username, hashed_password)
        )
        row = cursor.fetchone()
        cursor.close()
        conn.close()

        if row:
            print(f"\n[Success] Welcome back, {row[1]}!")
            return row # returns tuple (id, username)
        else:
            print("\n[Error] Invalid username or password.")
            return None
    except Error as e:
        print(f"[Error] Login failed: {e}")
        return None


def auth_menu(config):
    """
    Authentication loop gateway that must be cleared before entering the weather menu.
    """
    while True:
        print("\n" + "="*50)
        print("     WEATHER LOGGER - AUTHENTICATION GATEWAY")
        print("="*50)
        print(" 1. Login")
        print(" 2. Register new account")
        print(" 3. Exit")
        print("="*50)
        
        choice = input("Select an option (1-3): ").strip()
        
        if choice == "1":
            session = login_user(config)
            if session:
                return session # Returns (user_id, username)
        elif choice == "2":
            register_user(config)
        elif choice == "3":
            print("\nThank you for using Weather Data Logger. Goodbye!\n")
            sys.exit(0)
        else:
            print("\n[Invalid Selection] Please select 1, 2, or 3.")


# ==========================================
# 3. API Caller Function
# ==========================================

def fetch_weather(city, api_key):
    """
    Calls WeatherAPI.com to fetch current weather details for a given city.
    Returns parsed dictionary of results or None if error.
    """
    url = "http://api.weatherapi.com/v1/current.json"
    params = {
        "key": api_key,
        "q": city
    }
    try:
        response = requests.get(url, params=params, timeout=10)
        
        if response.status_code == 200:
            return response.json()
        elif response.status_code == 400:
            err_msg = response.json().get("error", {}).get("message", "Invalid Location / Request Error")
            print(f"\n[Error] Weather API Error: {err_msg}")
        elif response.status_code == 403:
            print("\n[Error] Weather API Error: Invalid or expired API Key.")
        else:
            print(f"\n[Error] Weather API returned status code: {response.status_code}")
    except requests.exceptions.Timeout:
        print("\n[Error] The request timed out. Please check your internet connection.")
    except requests.exceptions.ConnectionError:
        print("\n[Error] Connection error. Please verify you are online.")
    except Exception as e:
        print(f"\n[Error] An unexpected error occurred while fetching weather: {e}")
    return None


# ==========================================
# 4. Database Insertion Function
# ==========================================

def insert_weather_data(config, weather_data, user_id):
    """
    Inserts a retrieved weather report record into the database, linked to user_id.
    """
    try:
        conn = get_db_connection(config, use_db=True)
        cursor = conn.cursor()
        
        # Get current date & time
        now = datetime.datetime.now()
        search_date = now.date()
        search_time = now.time().strftime("%H:%M:%S")

        # Extracted values from API JSON structure
        location = weather_data.get("location", {})
        current = weather_data.get("current", {})
        
        city = location.get("name")
        country = location.get("country")
        temp_c = current.get("temp_c")
        humidity = current.get("humidity")
        wind_kph = current.get("wind_kph")
        condition_text = current.get("condition", {}).get("text", "Unknown")
        
        # Bonus Details
        feelslike_c = current.get("feelslike_c")
        pressure_mb = current.get("pressure_mb")
        vis_km = current.get("vis_km")
        uv = current.get("uv")
        
        # Raw response json string
        raw_response_str = json.dumps(weather_data)

        query = """
        INSERT INTO weather_reports (
            user_id, city, country, temperature, humidity, wind_speed, `condition`, 
            search_date, search_time, feels_like, pressure, visibility, uv_index, raw_response
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """
        
        values = (
            user_id, city, country, temp_c, humidity, wind_kph, condition_text,
            search_date, search_time, feelslike_c, pressure_mb, vis_km, uv, raw_response_str
        )
        
        cursor.execute(query, values)
        conn.commit()
        cursor.close()
        conn.close()
        return True
    except Error as e:
        print(f"[Error] Failed to save search history to database: {e}")
        return False


# ==========================================
# 5. View / Read Database History Functions
# ==========================================

def view_history(config, user_id):
    """
    Queries and lists all search history records for the logged-in user.
    """
    try:
        conn = get_db_connection(config, use_db=True)
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, city, country, temperature, `condition`, search_date, search_time FROM weather_reports WHERE user_id = %s ORDER BY id ASC", 
            (user_id,)
        )
        rows = cursor.fetchall()
        cursor.close()
        conn.close()

        if not rows:
            print("\n You have no weather searches recorded in your history.")
            return

        print("\n" + "="*85)
        print(f"{'ID':<6} | {'City':<18} | {'Country':<18} | {'Temp':<7} | {'Condition':<18} | {'Date & Time':<12}")
        print("="*85)
        for row in rows:
            record_id, city, country, temp, cond, s_date, s_time = row
            dt_str = f"{s_date} {s_time}"
            print(f"{record_id:<6} | {city:<18} | {country:<18} | {temp:>4.1f}°C | {cond:<18} | {dt_str}")
        print("="*85)
        
    except Error as e:
        print(f"[Error] Failed to fetch history: {e}")


def view_last_search(config, user_id):
    """
    Retrieves and displays the single most recently logged search for the logged-in user.
    """
    try:
        conn = get_db_connection(config, use_db=True)
        cursor = conn.cursor()
        query = """
        SELECT id, city, country, temperature, humidity, wind_speed, `condition`, 
               search_date, search_time, feels_like, pressure, visibility, uv_index 
        FROM weather_reports 
        WHERE user_id = %s
        ORDER BY id DESC LIMIT 1
        """
        cursor.execute(query, (user_id,))
        row = cursor.fetchone()
        cursor.close()
        conn.close()

        if not row:
            print("\n You have not performed any weather searches yet.")
            return

        # Display details
        rec_id, city, country, temp, humidity, wind, cond, s_date, s_time, feels, press, vis, uv = row
        print("\n" + "-"*40)
        print("         YOUR LAST WEATHER SEARCH")
        print("-"*40)
        print(f"Record ID    : {rec_id}")
        print(f"City         : {city}, {country}")
        print(f"Temperature  : {temp}°C (Feels like: {feels}°C)")
        print(f"Condition    : {cond}")
        print(f"Humidity     : {humidity}%")
        print(f"Wind Speed   : {wind} km/h")
        print(f"Pressure     : {press} mb")
        print(f"Visibility   : {vis} km")
        print(f"UV Index     : {uv}")
        print(f"Logged On    : {s_date} at {s_time}")
        print("-"*40)
        
    except Error as e:
        print(f"[Error] Failed to retrieve last search: {e}")


def view_hottest_city(config, user_id):
    """
    Retrieves and displays the hottest recorded search for the logged-in user.
    """
    try:
        conn = get_db_connection(config, use_db=True)
        cursor = conn.cursor()
        query = """
        SELECT city, country, temperature, `condition`, search_date, search_time 
        FROM weather_reports 
        WHERE user_id = %s
        ORDER BY temperature DESC LIMIT 1
        """
        cursor.execute(query, (user_id,))
        row = cursor.fetchone()
        cursor.close()
        conn.close()

        if not row:
            print("\n No records found in your history.")
            return

        city, country, temp, cond, s_date, s_time = row
        print("\n" + "-"*40)
        print("        YOUR HOTTEST CITY CHECKED")
        print("-"*40)
        print(f"City         : {city}")
        print(f"Country      : {country}")
        print(f"Temperature  : {temp}°C")
        print(f"Condition    : {cond}")
        print(f"Logged On    : {s_date} {s_time}")
        print("-"*40)
        
    except Error as e:
        print(f"[Error] Failed to fetch hottest city: {e}")


def view_coldest_city(config, user_id):
    """
    Retrieves and displays the coldest recorded search for the logged-in user.
    """
    try:
        conn = get_db_connection(config, use_db=True)
        cursor = conn.cursor()
        query = """
        SELECT city, country, temperature, `condition`, search_date, search_time 
        FROM weather_reports 
        WHERE user_id = %s
        ORDER BY temperature ASC LIMIT 1
        """
        cursor.execute(query, (user_id,))
        row = cursor.fetchone()
        cursor.close()
        conn.close()

        if not row:
            print("\n No records found in your history.")
            return

        city, country, temp, cond, s_date, s_time = row
        print("\n" + "-"*40)
        print("        YOUR COLDEST CITY CHECKED")
        print("-"*40)
        print(f"City         : {city}")
        print(f"Country      : {country}")
        print(f"Temperature  : {temp}°C")
        print(f"Condition    : {cond}")
        print(f"Logged On    : {s_date} {s_time}")
        print("-"*40)
        
    except Error as e:
        print(f"[Error] Failed to fetch coldest city: {e}")


def view_statistics(config, user_id):
    """
    Displays summary statistical data computed directly in MySQL using aggregation functions for current user.
    """
    try:
        conn = get_db_connection(config, use_db=True)
        cursor = conn.cursor()
        query = """
        SELECT COUNT(*), MAX(temperature), MIN(temperature), AVG(temperature) 
        FROM weather_reports
        WHERE user_id = %s
        """
        cursor.execute(query, (user_id,))
        total_searches, max_temp, min_temp, avg_temp = cursor.fetchone()
        cursor.close()
        conn.close()

        if total_searches == 0 or max_temp is None:
            print("\n No records available in your history to compile statistics.")
            return

        print("\n" + "="*40)
        print("        YOUR WEATHER LOG STATISTICS")
        print("="*40)
        print(f" Total Searches Logged : {total_searches}")
        print(f" Highest Temperature   : {max_temp:.1f}°C")
        print(f" Lowest Temperature    : {min_temp:.1f}°C")
        print(f" Average Temperature   : {avg_temp:.2f}°C")
        print("="*40)

    except Error as e:
        print(f"[Error] Failed to load statistics: {e}")


# ==========================================
# 6. History Deletion Function
# ==========================================

def delete_history(config, user_id):
    """
    Handles history records deletion with different granularity, scoped to current user.
    """
    print("\n" + "-"*35)
    print("      DELETE WEATHER HISTORY")
    print("-"*35)
    print(" 1. Delete a specific record by ID")
    print(" 2. Delete all records for a specific City")
    print(" 3. Clear ALL your search history")
    print(" 4. Cancel")
    print("-"*35)
    
    choice = input("Select an option (1-4): ").strip()
    
    if choice == "4" or not choice:
        print("Deletion canceled.")
        return

    try:
        conn = get_db_connection(config, use_db=True)
        cursor = conn.cursor()

        if choice == "1":
            rec_id = input("Enter Record ID to delete: ").strip()
            if not rec_id.isdigit():
                print("Invalid ID. Must be an integer.")
                cursor.close()
                conn.close()
                return
            
            # Check if exists and belongs to current user
            cursor.execute("SELECT id FROM weather_reports WHERE id = %s AND user_id = %s", (rec_id, user_id))
            if not cursor.fetchone():
                print(f"Record with ID {rec_id} not found in your history.")
            else:
                cursor.execute("DELETE FROM weather_reports WHERE id = %s AND user_id = %s", (rec_id, user_id))
                conn.commit()
                print(f"[Success] Record ID {rec_id} deleted successfully.")
                
        elif choice == "2":
            city_name = input("Enter City Name to delete: ").strip()
            if not city_name:
                print("City name cannot be empty.")
                cursor.close()
                conn.close()
                return
            
            cursor.execute("SELECT COUNT(*) FROM weather_reports WHERE LOWER(city) = LOWER(%s) AND user_id = %s", (city_name, user_id))
            count = cursor.fetchone()[0]
            
            if count == 0:
                print(f"No records found for city '{city_name}' in your history.")
            else:
                cursor.execute("DELETE FROM weather_reports WHERE LOWER(city) = LOWER(%s) AND user_id = %s", (city_name, user_id))
                conn.commit()
                print(f"[Success] Deleted {count} records matching city '{city_name}' from your history.")

        elif choice == "3":
            confirm = input("Are you absolutely sure you want to delete ALL your history? (y/N): ").strip().lower()
            if confirm == 'y':
                cursor.execute("DELETE FROM weather_reports WHERE user_id = %s", (user_id,))
                conn.commit()
                print("[Success] All your weather reports have been successfully cleared.")
            else:
                print("Deletion canceled.")
        else:
            print("Invalid option.")

        cursor.close()
        conn.close()

    except Error as e:
        print(f"[Error] Database operation failed: {e}")


# ==========================================
# 7. File Export Function
# ==========================================

def export_history(config, user_id, filename="weather_history.txt"):
    """
    Fetches all weather reports belonging to the user and formats them into a clean text file.
    """
    try:
        conn = get_db_connection(config, use_db=True)
        cursor = conn.cursor()
        cursor.execute("SELECT city, temperature, `condition` FROM weather_reports WHERE user_id = %s ORDER BY id ASC", (user_id,))
        rows = cursor.fetchall()
        cursor.close()
        conn.close()

        if not rows:
            print("\n No records found in your history to export.")
            return

        with open(filename, "w", encoding="utf-8") as f:
            for row in rows:
                city, temp, cond = row
                f.write(f"{city} | {temp:.0f}°C | {cond}\n\n")

        print(f"\n[Success] Exported {len(rows)} records to {filename}")

    except Error as e:
        print(f"[Error] Database connection failed: {e}")
    except IOError as e:
        print(f"[Error] File write failed: {e}")


# ==========================================
# 8. Check Weather Action (Option 1 Helper)
# ==========================================

def check_weather_flow(config, user_id):
    """
    Complete flow for checking a city's weather:
    Prompts user -> Calls API -> Displays details -> Saves to database linked to user_id
    """
    city = input("\nEnter City Name: ").strip()
    if not city:
        print("[Error] City name cannot be empty.")
        return

    print(f"\nFetching weather details for '{city}'...")
    weather_data = fetch_weather(city, config["api_key"])
    
    if not weather_data:
        return

    location = weather_data.get("location", {})
    current = weather_data.get("current", {})
    
    city_name = location.get("name")
    country = location.get("country")
    temp_c = current.get("temp_c")
    humidity = current.get("humidity")
    wind_kph = current.get("wind_kph")
    condition_text = current.get("condition", {}).get("text")
    
    # Extra fields (Bonus challenge 1)
    feelslike_c = current.get("feelslike_c")
    pressure_mb = current.get("pressure_mb")
    vis_km = current.get("vis_km")
    uv = current.get("uv")

    # Display report
    print("\n" + "-"*40)
    print("            Weather Report")
    print("-"*40)
    print(f"City        : {city_name}")
    print(f"Country     : {country}")
    print(f"Temperature : {temp_c:.1f}°C")
    print(f"Feels Like  : {feelslike_c:.1f}°C")
    print(f"Humidity    : {humidity}%")
    print(f"Wind Speed  : {wind_kph:.1f} km/h")
    print(f"Pressure    : {pressure_mb:.0f} mb")
    print(f"Visibility  : {vis_km:.1f} km")
    print(f"UV Index    : {uv:.1f}")
    print(f"Condition   : {condition_text}")
    print("-"*40)

    # Save to database
    print("Saving report to MySQL database...")
    if insert_weather_data(config, weather_data, user_id):
        print("[Success] Weather search logged successfully.")


# ==========================================
# Main Execution Loop
# ==========================================

def main():
    print("="*50)
    print("  Welcome to the Weather Data Logger System")
    print("="*50)

    # 1. Interactive Config Check
    config = setup_interactive_config()
    if not config.get("api_key"):
        print("[Fatal] API key is missing. Exiting.")
        sys.exit(1)

    # 2. Database & Table Setup
    print("Initializing Database connection...")
    if not init_database(config):
        print("[Fatal] Could not initialize database. Exiting.")
        sys.exit(1)
        
    print("[Success] Connected to MySQL database and verified schema.")

    # 3. Authentication Loop
    user_id, username = auth_menu(config)

    # 4. Interactive Weather Menu Loop
    while True:
        print("\n" + "="*45)
        print(f"       MENU (Logged in as: {username})")
        print("="*45)
        print(" 1. Check Weather")
        print(" 2. View Weather History")
        print(" 3. View Last Weather Search")
        print(" 4. Hottest City Checked")
        print(" 5. Coldest City Checked")
        print(" 6. Delete Weather History")
        print(" 7. Export Weather History")
        print(" 8. Statistics Dashboard")
        print(" 9. Logout")
        print("10. Exit")
        print("="*45)
        
        choice = input("Enter choice (1-10): ").strip()
        
        if choice == "1":
            check_weather_flow(config, user_id)
        elif choice == "2":
            view_history(config, user_id)
        elif choice == "3":
            view_last_search(config, user_id)
        elif choice == "4":
            view_hottest_city(config, user_id)
        elif choice == "5":
            view_coldest_city(config, user_id)
        elif choice == "6":
            delete_history(config, user_id)
        elif choice == "7":
            export_history(config, user_id)
        elif choice == "8":
            view_statistics(config, user_id)
        elif choice == "9":
            print(f"\nLogging out '{username}'...")
            user_id, username = auth_menu(config)
        elif choice == "10":
            print("\nThank you for using Weather Data Logger System. Goodbye!\n")
            break
        else:
            print("\n[Invalid Selection] Please choose a number between 1 and 10.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nProcess interrupted by user. Exiting.")
        sys.exit(0)
