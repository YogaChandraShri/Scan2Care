from flask import Flask, request, jsonify, send_file,redirect, url_for,render_template,session
import smtplib
from email.message import EmailMessage
import os
import json
import re,time
from werkzeug.utils import secure_filename
from google import genai
import PIL.Image
import mysql.connector

def get_db_connection():
    try:
        return mysql.connector.connect(
            host="scan2care-db.mysql.database.azure.com",
            user="adminuser@scan2care-db",
            password="yoga@2006",
            database="scan2care",
            ssl_disabled=False
        )
    except Exception as e:
        print("DB ERROR:", e)
        return None

from utils import (
    preprocess_scan,
    format_report_text,
    generate_pdf
)

app = Flask(__name__)
app.secret_key = "scan2care_secret_key"

UPLOAD_FOLDER = "uploads"
REPORT_FOLDER = "reports"

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(REPORT_FOLDER, exist_ok=True)

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["REPORT_FOLDER"] = REPORT_FOLDER


@app.route("/test_db")
def test_db():
    try:
        conn = get_db_connection()
        return "✅ Database Connected Successfully!"
    except Exception as e:
        return f"❌ Error: {e}"

@app.route("/login", methods=["POST"])
def login():

    username = request.form["username"]
    password = request.form["password"]
    role = request.form["role"]

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute(
        "SELECT * FROM users WHERE name=%s AND password=%s AND role=%s",
        (username, password, role)
    )

    user = cursor.fetchone()

    cursor.close()
    conn.close()

    if user:
        session["user_id"] = user["id"]
        session["username"] = user["name"]
        session["role"] = user["role"]
        session["email"] = user["email"]

        if user["role"] == "admin":
            return redirect(url_for("admin_dashboard"))
        else:
            return redirect(url_for("user_dashboard"))

    return "<script>alert('Invalid Login'); window.history.back();</script>"

# ==========================
# 1️⃣ HOME ROUTE
# ==========================
@app.route("/")
def home():
    return render_template("login.html")

@app.route("/admin_dashboard")
def admin_dashboard():
    if "role" not in session or session["role"] != "admin":
        return redirect(url_for("home"))
    return render_template("admin_dashboard.html")

@app.route("/schedule")
def schedule():

    if "role" not in session or session["role"] != "admin":
        return redirect(url_for("home"))

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT * FROM schedules ORDER BY date DESC, time DESC")
    appointments = cursor.fetchall()

    cursor.close()
    conn.close()

    return render_template("schedule.html", appointments=appointments)
    

@app.route("/appointment")
def appointment():
    if "role" not in session or session["role"] != "patient":
        return redirect(url_for("home"))
    return render_template("appointment.html")

@app.route("/retinal_scan")
def retinal_scan():
    if "role" not in session or session["role"] != "admin":
        return redirect(url_for("home"))
    return render_template("retinal_scan.html")

@app.route("/admin_settings")
def admin_settings():
    if "role" not in session or session["role"] != "admin":
        return redirect(url_for("home"))
    return render_template("settings_admin.html")

@app.route("/admin_reports")
def report():

    if session["role"] != "admin":
        return redirect(url_for("home"))

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT * FROM reports ORDER BY created_at DESC")
    reports = cursor.fetchall()

    cursor.close()
    conn.close()

    return render_template("admin_report.html", reports=reports)

@app.route("/user_dashboard")
def user_dashboard():
    if "role" not in session or session["role"] != "patient":
        return redirect(url_for("home"))
    return render_template("user_dashboard.html")

@app.route("/reports/<filename>")
def download_report(filename):
    file_path = os.path.join(app.config["REPORT_FOLDER"], filename)

    if not os.path.exists(file_path):
        return jsonify({"error": "Report not found"}), 404

    return send_file(file_path, as_attachment=True)

@app.route("/my_reports")
def reports():

    email=session["email"]

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute(
        "SELECT * FROM reports WHERE patient_email=%s ORDER BY created_at DESC",(email,)
    )

    reports = cursor.fetchall()

    cursor.close()
    conn.close()

    return render_template("user_report.html", reports=reports)

@app.route("/user_settings")
def user_settings():
    if "role" not in session or session["role"] != "patient":
        return redirect(url_for("home"))
    return render_template("settings_user.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))

# ==========================
# 2️⃣ IMAGE UPLOAD + ANALYSIS
# ==========================
@app.route("/analyze", methods=["POST"])
def analyze():

    if "image" not in request.files:
        return jsonify({"error": "No image uploaded"}), 400
    
    patient_name = request.form.get("patient_name")
    file = request.files["image"]
    filename = secure_filename(file.filename)
    upload_path = os.path.join(app.config["UPLOAD_FOLDER"], filename)
    file.save(upload_path)
    print("✅ Image uploaded:", upload_path)
    try:
        # Preprocess
        processed_path = preprocess_scan(upload_path)
        raw_image = PIL.Image.open(processed_path)

        # Gemini Client
        client = genai.Client(api_key="")
        
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=[
                """
You are an AI Radiology Assistant.
Strictly analyze the provided medical scan image.
IMPORTANT:
Return output in STRICT JSON format only.
Do not include markdown or explanations.
Use EXACTLY this structure:

{
  "patient_name": "Unknown",
  "Technique": "",
  "Findings": {
    "affected_organs": [
      {
        "organ_name": "",
        "anatomical_location": "",
        "observed_abnormality": "",
        "approximate_size": "",
        "severity_level": "",
        "spread_extent": "",
        "confidence_level": ""
      }
    ],
    "other_observations": ""
  },
  "Impression": {
    "summary": "",
    "possible_condition": "",
    "recommended_next_step": "Clinical correlation and radiologist review required.",
    "diagnostic_certainty": ""
  }
}
            """ ,
                raw_image
            ]
        )
        print("✅ Gemini response:", response.text)
        raw_text = response.text
        json_match = re.search(r'\{.*\}', raw_text, re.DOTALL)

        if not json_match:
            return jsonify({"error": "Invalid JSON from AI"}), 500
        
        
        report_data = json.loads(json_match.group(0))
        report_data["patient_name"] = patient_name
        # Format report
        formatted_text = format_report_text(report_data)

        # Generate PDF
        patient_email = request.form.get("patient_email") 

        filename = f"report_{patient_email}_{int(time.time())}.pdf"

        output_pdf_path = os.path.join(
            app.config["REPORT_FOLDER"],
            filename)

        generate_pdf(formatted_text, processed_path, output_pdf_path)
        conn = get_db_connection()
        cursor = conn.cursor()

        sql = """
        INSERT INTO reports (patient_name,patient_email,report_filename)
        VALUES (%s,%s,%s)
        """

        cursor.execute(sql, (patient_name,patient_email,filename))

        conn.commit()
        cursor.close()
        conn.close()
        return jsonify({"message": "✅ Report generated successfully!","filename": filename})

    except Exception as e:
        return jsonify({"success": False, "message": f"❌ Error: {str(e)}"}), 500


# ==========================
# 3️⃣ DOWNLOAD REPORT
# ==========================


@app.route("/book_appointment", methods=["POST"])
def book_appointment():
    user_name = request.form["user_name"]
    date = request.form["date"]
    time = request.form["time"]
    scan_type = request.form["scan_type"]

    conn = get_db_connection()
    cursor = conn.cursor()

    sql = "INSERT INTO schedules (user_name, date, time, scan_type) VALUES (%s, %s, %s, %s)"
    cursor.execute(sql, (user_name, date, time, scan_type))
    conn.commit()

    cursor.close()
    conn.close()

    return """
        <script>
            alert('✅ Appointment Scheduled Successfully!');
            window.history.back();
        </script>
    """


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":

        name = request.form['name']
        email = request.form['email']
        password = request.form['password']
        confirm_password = request.form['confirm_password']
        role = request.form['role']

        if password != confirm_password:
            return "Passwords do not match"
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO users (name, email, password, role)
            VALUES (%s, %s, %s, %s)
        """, (name, email, password, role))

        conn.commit()
        cursor.close()

        return redirect(url_for('home'))

    return render_template("register.html")

@app.route("/email_function", methods=["POST"])
def send_email_with_attachment():

    sender_email = "yogachandrashri18@gmail.com"
    sender_password = ""

    patient_email = request.form.get('patient_email')
    hospital_email = request.form.get('hospital_email')   # 👉 Put your admin/center email here

    # Combine both emails
    recipients = [patient_email, hospital_email]

    msg = EmailMessage()
    msg["Subject"] = "Your Scan Report - Scan2Care"
    msg["From"] = sender_email
    msg["To"] = ", ".join(recipients)

    msg.set_content(
        "Dear Patient,\n\n"
        "Please find your scan report attached.\n\n"
        "Thank you for choosing Scan2Care."
    )

    attachment_path = request.form.get("filename")
    attachment_path="reports/"+attachment_path
    # Attach PDF
    with open(attachment_path, "rb") as f:
        file_data = f.read()
        file_name = os.path.basename(attachment_path)
        msg.add_attachment(
            file_data,
            maintype="application",
            subtype="pdf",
            filename=file_name
        )

    # Send email
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
        smtp.login(sender_email, sender_password)
        smtp.send_message(msg)

    return jsonify({"message": "✅ Email sent to Patient and Hospital successfully!"})

# ==========================
# RUN SERVER
# ==========================
import os

if __name__ == "__main__":
    app.run(
        debug=True,
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000))
    )
