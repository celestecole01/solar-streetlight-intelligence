"""Fleet PDF and CSV reports. Input is a plain dict assembled from the database, so this stays testable."""
import csv
import io
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

SOURCE_WARNING = {
    "virtual_twin": "SIMULATED DATA - produced by the Digital Twin. Not physical measurements.",
    "sample_fixture": "SAMPLE FIXTURE DATA - synthetic test data. Not physical measurements.",
    "csv_import": "IMPORTED CSV DATA - origin not independently verified.",
    "live_esp32": "Live ESP32 telemetry. Verification status per record; see limitations.",
}


def _fmt(v, nd=1):
    return "n/a" if v is None else (f"{v:.{nd}f}" if isinstance(v, float) else str(v))


def _table(rows, widths=None):
    t = Table(rows, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                           ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTSIZE", (0, 0), (-1, -1), 8),
                           ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                           ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f1f5f9")])]))
    return t


def build_fleet_pdf(data: dict) -> bytes:
    """data: {data_source, generated_at, period, poles:[...], incidents:[...], kpis:{...}, work_orders:[...]}"""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm,
                            bottomMargin=15 * mm, title="SSI Fleet Report")
    st = getSampleStyleSheet()
    src = data["data_source"]
    el = [Paragraph("Solar Streetlight Intelligence - Fleet Report", st["Title"]),
          Paragraph(f"Data source: <b>{src}</b>", st["Normal"]),
          Paragraph(SOURCE_WARNING.get(src, ""), st["Normal"]),
          Paragraph(f"Generated: {data['generated_at']} &nbsp; Period: {data['period']}", st["Normal"]), Spacer(1, 6 * mm)]
    el.append(Paragraph("Fleet energy summary", st["Heading2"]))
    rows = [["Pole", "Zone", "Generated Wh", "Consumed Wh", "Net Wh", "Coverage %", "Source"]]
    for p in data["poles"]:
        rows.append([p["uid"], p["zone"], _fmt(p.get("generated_wh")), _fmt(p.get("consumed_wh")),
                     _fmt(p.get("net_wh")), _fmt(p.get("coverage_pct")), p["data_source"]])
    el.append(_table(rows))
    el.append(Paragraph("Energy totals are integrated only across intervals within the allowed gap; "
                        "missing telemetry is never interpolated.", st["Italic"]))
    el.append(Paragraph("Incidents (probable causes until confirmed)", st["Heading2"]))
    rows = [["ID", "Pole", "Root cause (probable)", "Severity", "Status", "Verification", "Priority"]]
    for i in data["incidents"]:
        rows.append([i["id"], i["uid"], i["root_cause_type"], i["severity"], i["status"], i["verification_status"], _fmt(i.get("priority"))])
    if len(rows) == 1:
        rows.append(["-", "-", "No incidents in period", "-", "-", "-", "-"])
    el.append(_table(rows))
    k = data["kpis"]
    el.append(Paragraph("O&M KPIs", st["Heading2"]))
    rows = [["KPI", "Value", "Note"],
            ["Availability", _fmt(k.get("availability"), 4), k.get("reasons", {}).get("availability", "")],
            ["MTTR (h)", _fmt(k.get("mttr_hours")), k.get("reasons", {}).get("mttr_hours", "")],
            ["MTBF (h)", _fmt(k.get("mtbf_hours")), k.get("reasons", {}).get("mtbf_hours", "")],
            ["False-alert rate", _fmt(k.get("false_alert_rate"), 3), k.get("reasons", {}).get("false_alert_rate", "")],
            ["Estimated Wh recoverable", _fmt(k.get("estimated_wh_recoverable")), "ESTIMATE, not a measurement"]]
    el.append(_table(rows))
    el.append(Spacer(1, 4 * mm))
    el.append(Paragraph("Limitations: ML scores are experimental; probable root causes require technician "
                        "confirmation; clear-sky values are estimates, not measured irradiance.", st["Italic"]))
    doc.build(el)
    return buf.getvalue()


def build_fleet_csv(data: dict) -> str:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["data_source", "pole", "zone", "generated_wh", "consumed_wh", "net_wh", "coverage_pct", "row_source"])
    for p in data["poles"]:
        w.writerow([data["data_source"], p["uid"], p["zone"], p.get("generated_wh"), p.get("consumed_wh"),
                    p.get("net_wh"), p.get("coverage_pct"), p["data_source"]])
    return out.getvalue()
