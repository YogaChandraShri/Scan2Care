from flask import Flask, request, jsonify, send_file,redirect, url_for,render_template,session
import smtplib
from email.message import EmailMessage
import os
import json
import re
from werkzeug.utils import secure_filename
from google import genai
import PIL.Image
import mysql.connector

def get_db_connection():
    return mysql.connector.connect(
        host="localhost",
        user="root",
        password="",      # Put your MySQL password if you have one
        database="scan2care"
    )

from utils import (
    preprocess_scan,
    format_report_text,
    generate_pdf
)

app = Flask(__name__)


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

# ==========================
# 1️⃣ HOME ROUTE
# ==========================
@app.route("/")
def home():
    return render_template("login.html")

@app.route("/admin_dashboard")
def admin_dashboard():
    return render_template("admin_dashboard.html")

@app.route("/schedule")
def schedule():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT * FROM schedules ORDER BY date DESC, time DESC")
    appointments = cursor.fetchall()

    cursor.close()
    conn.close()

    return render_template("schedule.html", appointments=appointments)
    

@app.route("/appointment")
def appointment():
    return render_template("appointment.html")

@app.route("/retinal_scan")
def retinal_scan():
    return render_template("retinal_scan.html")

@app.route("/admin_settings")
def admin_settings():
    return render_template("settings_admin.html")

@app.route("/report")
def report():
    return render_template("report.html")

@app.route("/user_dashboard")
def user_dashboard():
    return render_template("user_dashboard.html")

@app.route("/user_report")
def user_report():
    return render_template("report.html")

@app.route("/user_settings")
def user_settings():
    return render_template("settings_user.html")


# ==========================
# 2️⃣ IMAGE UPLOAD + ANALYSIS
# ==========================
@app.route("/analyze", methods=["POST"])
def analyze():

    if "image" not in request.files:
        return jsonify({"error": "No image uploaded"}), 400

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
        client = genai.Client(api_key="AIzaSyCyCZUSowEhUbXtjzkZJrG5cF5ZcMpmOFM")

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

        # Format report
        formatted_text = format_report_text(report_data)

        # Generate PDF
        output_pdf_path = os.path.join(
            app.config["REPORT_FOLDER"],
            "Medical_Report.pdf"
        )

        generate_pdf(formatted_text, processed_path, output_pdf_path)

        return jsonify({"message": "✅ Report generated successfully!"})

    except Exception as e:
        return jsonify({"success": False, "message": f"❌ Error: {str(e)}"}), 500



# ==========================
# 3️⃣ DOWNLOAD REPORT
# ==========================
@app.route("/download-report", methods=["GET"])
def download_report():
    file_path = os.path.join(app.config["REPORT_FOLDER"], "Medical_Report.pdf")

    if not os.path.exists(file_path):
        return jsonify({"error": "Report not found"}), 404

    return send_file(file_path, as_attachment=True)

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

@app.route("/email_function",methods=["POST"])
def send_email_with_attachment(attachment_path="reports/Medical_Report.pdf"):
    sender_email = "yogachandrashri18@gmail.com"
    sender_password = "zaye pebe pjdr btvm"  # Use an app password if using Gmail with 2FA

    msg = EmailMessage()
    msg["Subject"] = "Your scan Report"
    msg["From"] = sender_email
    msg["To"] = request.form.get('email')
    msg.set_content("Refer the attached file. Thanks for scanning in our scan2care center")

    # Attach the PDF
    with open(attachment_path, "rb") as f:
        file_data = f.read()
        file_name = os.path.basename(attachment_path)
        msg.add_attachment(file_data, maintype="application", subtype="pdf", filename=file_name)

    # Send the email
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
        smtp.login(sender_email, sender_password)
        smtp.send_message(msg)
    
    return jsonify({"message": "✅ Email sent successfully!"})


# ==========================
# RUN SERVER
# ==========================
if __name__ == "__main__":
    app.run(debug=True,host='127.0.0.1',port=5000)





