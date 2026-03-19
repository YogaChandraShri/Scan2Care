import cv2
import os
import numpy as np
from datetime import datetime
from fpdf import FPDF
import matplotlib
matplotlib.use("Agg")   # Disable Tkinter GUI backend
import matplotlib.pyplot as plt


# =====================================================
# 1️⃣ IMAGE PREPROCESSING
# =====================================================
def preprocess_scan(image_path):
    """
    Resize and standardize uploaded scan image
    """
    img = cv2.imread(image_path)

    if img is None:
        raise ValueError(f"Could not find image at {image_path}")

    img = cv2.resize(img, (1024, 1024))

    processed_path = image_path.replace(".", "_processed.")
    cv2.imwrite(processed_path, img)

    return processed_path


# =====================================================
# 2️⃣ FORMAT JSON → TEXT REPORT
# =====================================================
def format_report_text(data):
    """
    Convert structured AI JSON into formatted medical report text
    """
    lines = []

    lines.append("DIAGNOSTIC IMAGING CENTER - AI REPORT")
    lines.append("=" * 55)
    lines.append(f"Generated on: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append("")
    lines.append(f"Patient Name: {data.get('patient_name', 'Unknown')}")
    lines.append("")

    # ----------------------
    # Technique
    # ----------------------
    lines.append("TECHNIQUE")
    lines.append("-" * 30)
    lines.append(data.get("Technique", "Not Available"))
    lines.append("")

    # ----------------------
    # Findings
    # ----------------------
    lines.append("FINDINGS")
    lines.append("-" * 30)

    findings = data.get("Findings", {})
    organs = findings.get("affected_organs", [])

    if organs:
        for organ in organs:
            lines.append(f"Organ: {organ.get('organ_name', 'N/A')}")
            lines.append(f"Location: {organ.get('anatomical_location', 'N/A')}")
            lines.append(f"Abnormality: {organ.get('observed_abnormality', 'N/A')}")
            lines.append(f"Approximate Size: {organ.get('approximate_size', 'N/A')}")
            lines.append(f"Severity Level: {organ.get('severity_level', 'N/A')}")
            lines.append(f"Spread Extent: {organ.get('spread_extent', 'N/A')}")
            lines.append(f"Confidence Level: {organ.get('confidence_level', 'N/A')}")
            lines.append("")
    else:
        lines.append("No significant abnormalities detected.")
        lines.append("")

    if findings.get("other_observations"):
        lines.append("Other Observations:")
        lines.append(findings.get("other_observations"))
        lines.append("")

    # ----------------------
    # Impression
    # ----------------------
    impression = data.get("Impression", {})

    lines.append("IMPRESSION")
    lines.append("-" * 30)
    lines.append(f"Summary: {impression.get('summary', 'N/A')}")
    lines.append(f"Possible Condition: {impression.get('possible_condition', 'N/A')}")
    lines.append(f"Diagnostic Certainty: {impression.get('diagnostic_certainty', 'N/A')}")
    lines.append(f"Recommended Next Step: {impression.get('recommended_next_step', 'Clinical review required.')}")
    lines.append("")
    lines.append("----------------------------------------------------")
    lines.append("NOTE: This is an AI-generated screening report.")
    lines.append("This is NOT a confirmed medical diagnosis.")
    lines.append("Radiologist review is required.")

    return "\n".join(lines)


# =====================================================
# 3️⃣ FUNDUS STRUCTURAL ANALYSIS (CDR Calculation)
# =====================================================
def detect_optic_disc(image):
    """
    Robust optic disc detection using brightest region detection.
    Works better for fundus images than strict Hough circle detection.
    """

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

    # Smooth image
    gray = cv2.GaussianBlur(gray, (9, 9), 0)

    # Find brightest pixel location (optic disc is brightest)
    minVal, maxVal, minLoc, maxLoc = cv2.minMaxLoc(gray)

    x, y = maxLoc

    # Assume approximate disc radius
    r = 120

    # Ensure coordinates stay inside image
    h, w = gray.shape
    x = max(r, min(x, w - r))
    y = max(r, min(y, h - r))

    return x, y, r

def detect_optic_cup(image, disc_x, disc_y, disc_r):

    # Crop region around optic disc
    y1 = max(0, disc_y - disc_r)
    y2 = min(image.shape[0], disc_y + disc_r)
    x1 = max(0, disc_x - disc_r)
    x2 = min(image.shape[1], disc_x + disc_r)

    roi = image[y1:y2, x1:x2]

    if roi.size == 0:
        return int(disc_r * 0.3)

    # Convert to grayscale
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)

    # Improve contrast
    gray = cv2.GaussianBlur(gray, (5,5), 0)
    gray = cv2.equalizeHist(gray)

    # Adaptive threshold to detect cup
    thresh = cv2.adaptiveThreshold(
        gray,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV,
        11,
        2
    )

    # Morphology to remove noise
    kernel = np.ones((3,3), np.uint8)
    thresh = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, kernel)

    contours, _ = cv2.findContours(
        thresh,
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE
    )

    if contours:

        largest = max(contours, key=cv2.contourArea)

        (_, _), radius = cv2.minEnclosingCircle(largest)
        radius = int(radius)

        # ---- Safety Limits ----
        min_cup = int(disc_r * 0.15)
        max_cup = int(disc_r * 0.6)

        if radius < min_cup:
            radius = min_cup

        if radius > max_cup:
            radius = max_cup

        return radius

    else:
        # If cup not visible (normal retina case)
        return int(disc_r * 0.3)

def analyze_fundus(image_path):
    image = cv2.imread(image_path)

    disc_x, disc_y, disc_radius = detect_optic_disc(image)
    cup_radius = detect_optic_cup(image, disc_x, disc_y, disc_radius)

    disc_diameter = disc_radius * 2
    cup_diameter = cup_radius * 2
    cdr = round(cup_diameter / disc_diameter, 2)

    return disc_diameter, cup_diameter, cdr


# =====================================================
# 4️⃣ PDF GENERATION WITH DISEASE LOGIC
# =====================================================
def generate_pdf(report_text, scan_path, output_file):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Arial", size=11)
    pdf.multi_cell(0, 6, report_text)

    # Add scan image
    if os.path.exists(scan_path):
        pdf.add_page()
        pdf.set_font("Arial", size=12)
        pdf.cell(0, 10, "Reference Image Analyzed:", ln=True)
        pdf.image(scan_path, x=30, w=150)

    try:
        disc_diameter, cup_diameter, cdr = analyze_fundus(scan_path)

        # Graph generation
        labels = ["Optic Disc (px)", "Optic Cup (px)", "CDR"]
        values = [disc_diameter, cup_diameter, cdr]

        # ==============================
# Generate Graph
# ==============================

        graph_path = os.path.join(os.getcwd(), "fundus_graph.png")

        plt.figure(figsize=(6,4))

        bars = plt.bar(labels, values)

        plt.title("Fundus Retinal Measurements")
        plt.ylabel("Values")
        plt.xlabel("Measurement Type")

        # Add value labels on bars
        for bar in bars:
            height = bar.get_height()
            plt.text(
                bar.get_x() + bar.get_width()/2,
                height,
                f'{height}',
                ha='center',
                va='bottom'
            )

        plt.tight_layout()

        plt.savefig(graph_path, dpi=300)

        plt.close()
        # Add new page for analysis
        pdf.add_page()
        pdf.set_font("Arial", size=12)
        pdf.cell(0, 10, "Fundus Retinal Structural Analysis:", ln=True)

        pdf.set_font("Arial", size=11)
        pdf.cell(0, 8, f"Optic Disc Diameter: {disc_diameter} pixels", ln=True)
        pdf.cell(0, 8, f"Optic Cup Diameter: {cup_diameter} pixels", ln=True)
        pdf.cell(0, 8, f"Cup-to-Disc Ratio (CDR): {cdr}", ln=True)

        # -------------------------
        # Glaucoma Risk Interpretation
        # -------------------------
        if cdr < 0.4:
            retina_type = "Normal Retina"
            cup_size = "Small or Minimal Cup"
            result = "Normal"

        elif 0.4 <= cdr < 0.6:
            retina_type = "Possible Early Glaucoma"
            cup_size = "Medium Cup Enlargement"
            result = "Borderline"

        elif 0.6 <= cdr < 0.8:
            retina_type = "Glaucoma Suspected"
            cup_size = "Large Optic Cup"
            result = "Suspected"

        else:
            retina_type = "Advanced Glaucoma Risk"
            cup_size = "Very Large Cup"
            result = "High Risk"

        disease_status = f"""
        Retina Type: {retina_type}

        Optic Disc: Detected
        Optic Cup: {cup_size}

        Final Interpretation: {result}

        Clinical Recommendation:
        Further ophthalmic examination is recommended for confirmation.
        """
        pdf.ln(5)
        pdf.set_font("Arial", "B", 12)
        pdf.cell(0, 10, "Disease Interpretation:", ln=True)

        pdf.set_font("Arial", size=11)
        pdf.multi_cell(0, 8, disease_status)

        pdf.ln(5)
        pdf.image(graph_path, x=20, w=170)

    except Exception as e:
        pdf.add_page()
        pdf.set_font("Arial", size=11)
        pdf.cell(0, 10, "Fundus structural analysis could not be completed.", ln=True)
        pdf.cell(0, 10, str(e), ln=True)

    pdf.output(output_file)
    return output_file