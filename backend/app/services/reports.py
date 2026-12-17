"""Report builders and renderers (PDF, Excel, CSV, JSON preview).

A report is built once as a neutral structure (title, header metadata, sections of tables)
and rendered to any format, so every export carries the same content.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from xml.sax.saxutils import escape

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Assessment,
    AssessmentBlueprint,
    Enrollment,
    InterventionRecommendation,
    School,
    SchoolClass,
    Student,
    User,
)
from app.services.analytics import class_analytics, learner_analytics, recommendation_out
from app.services.item_analysis import analyze
from app.services.questions import TYPE_LABELS
from app.services.tos import LEVELS

FORMATS = {"pdf", "xlsx", "csv", "json"}
MIME = {
    "pdf": "application/pdf",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv; charset=utf-8",
}


@dataclass
class Section:
    heading: str
    columns: list[str]
    rows: list[list[Any]]
    note: str | None = None
    widths: list[float] | None = None  # relative widths for PDF


@dataclass
class Report:
    title: str
    meta: dict[str, Any]
    sections: list[Section] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    landscape: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "title": self.title, "meta": self.meta, "notes": self.notes,
            "sections": [{"heading": s.heading, "columns": s.columns, "rows": s.rows, "note": s.note}
                         for s in self.sections],
        }


def _fmt(v: Any) -> Any:
    if v is None:
        return ""
    if isinstance(v, float):
        return round(v, 3)
    if isinstance(v, bool):
        return "Yes" if v else "No"
    return v


def _pct(v: float | None) -> str:
    return "" if v is None else f"{v:.1f}%"


def _period(school_year: str | None, quarter: int | None) -> str:
    parts = [f"S.Y. {school_year}" if school_year else None, f"Quarter {quarter}" if quarter else None]
    return ", ".join(p for p in parts if p) or "-"


def _header(user: User, school: School | None, **extra: Any) -> dict[str, Any]:
    meta = {
        "School": school.name if school else "-",
        "School ID": (school.school_code if school else None) or "-",
        "Division": (school.division if school else None) or "-",
    }
    meta.update({k: (v if v not in (None, "") else "-") for k, v in extra.items()})
    meta["Prepared by"] = user.full_name
    meta["Generated"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return meta


def _assessment_classes(db: Session, a: Assessment) -> list[SchoolClass]:
    ids = [x.class_id for x in a.assignments if x.class_id]
    return list(db.scalars(select(SchoolClass).where(SchoolClass.id.in_(ids)))) if ids else []


def _assessment_meta(db: Session, user: User, a: Assessment) -> dict[str, Any]:
    classes = _assessment_classes(db, a)
    school = db.get(School, a.school_id) if a.school_id else None
    return _header(
        user, school,
        **{"Teacher": a.owner.full_name, "Subject": a.subject.name if a.subject else None,
           "Grade level": a.grade_level.name if a.grade_level else None,
           "Section(s)": ", ".join(sorted({c.section.name for c in classes})) or None,
           "Examination": a.title,
           "Reporting period": _period(classes[0].school_year if classes else None, a.quarter)})


def _class_meta(db: Session, user: User, cls: SchoolClass) -> dict[str, Any]:
    return _header(user, db.get(School, cls.school_id),
                   **{"Teacher": cls.teacher.full_name, "Subject": cls.subject.name,
                      "Grade level": cls.section.grade_level.name, "Section": cls.section.name,
                      "Class": cls.name, "Reporting period": _period(cls.school_year, None)})


# ---------------------------------------------------------------- builders
def exam_results(db: Session, user: User, a: Assessment) -> Report:
    from app.api.routes.assessments import results as results_view  # reuse the roster logic

    data = results_view(a.id, db, user)
    rows = [[i, r["name"], r["lrn"], r["status"].replace("_", " "), r["score"], r["max_score"], _pct(r["percentage"]),
             "" if r["passed"] is None else ("Passed" if r["passed"] else "Not yet passed"), r["attempts"]]
            for i, r in enumerate(data["rows"], 1)]
    s = data["summary"]
    rep = Report("Examination Results", _assessment_meta(db, user, a), landscape=True)
    rep.sections.append(Section("Summary", ["Measure", "Value"], [
        ["Learners assigned", s["assigned"]], ["Submitted", s["submitted"]], ["Fully graded", s["graded"]],
        ["Awaiting teacher review", s["needs_review"]], ["Mean percentage score (fully graded)", _pct(s["mean_percentage"])],
        ["Passed (fully graded)", s["passed"]], ["Passing percentage", _pct(a.passing_percentage)],
    ]))
    rep.sections.append(Section("Learner results",
                                ["#", "Learner", "LRN", "Status", "Score", "Max", "Percent", "Remarks", "Attempts"], rows,
                                widths=[0.4, 3, 1.6, 1.3, 0.8, 0.8, 0.9, 1.4, 0.8]))
    if s["needs_review"]:
        rep.notes.append("Some results are provisional: open-ended answers still await teacher grading.")
    return rep


def item_analysis_report(db: Session, user: User, a: Assessment) -> Report:
    data = analyze(db, a, persist=False)
    sm = data["summary"]
    rep = Report("Item Analysis Report", _assessment_meta(db, user, a), landscape=True)
    rs = sm["raw_scores"]
    rep.sections.append(Section("Test statistics", ["Statistic", "Value"], [
        ["Examinees", sm["n_examinees"]], ["Upper/lower group size", sm["group_size"]],
        ["Mean (raw)", rs["mean"]], ["Median (raw)", rs["median"]], ["Highest", rs["max"]], ["Lowest", rs["min"]],
        ["Standard deviation", rs["sd"]], ["Mean percentage score", _pct(sm["mps"])],
        ["Passing rate", _pct(sm["pass_rate"])],
        ["Distractor effectiveness", _pct(sm["distractor_effectiveness"])],
        ["Reliability (KR-20)", sm["kr20"] if sm["kr20"] is not None else "Not computed"],
    ]))
    rep.sections.append(Section(
        "Item statistics",
        ["#", "Type", "Item", "N", "Correct", "p", "Difficulty", "D", "Discrimination", "Recommendation"],
        [[it["order"], TYPE_LABELS.get(it["question_type"], it["question_type"]), it["stem"][:140], it["n_examinees"],
          it["n_correct"], it["difficulty_index"], it["difficulty_label"], it["discrimination_index"],
          it["discrimination_label"], (it["recommendation"] or "").replace("_", " ")] for it in data["items"]],
        widths=[0.4, 1.2, 4.5, 0.5, 0.7, 0.6, 1, 0.6, 1.1, 1.2]))
    dist_rows = []
    for it in data["items"]:
        for d in it["distractors"] or []:
            dist_rows.append([it["order"], d["label"], d["text"][:80], "Key" if d["is_correct"] else "Distractor",
                              d["count"], f"{d['percent']}%", d["upper"], d["lower"],
                              ", ".join(f.replace("_", " ") for f in d["flags"])])
    if dist_rows:
        rep.sections.append(Section("Distractor analysis",
                                    ["Item", "Option", "Text", "Role", "Count", "Percent", "Upper", "Lower", "Flags"],
                                    dist_rows, widths=[0.5, 0.6, 3.5, 0.9, 0.6, 0.8, 0.6, 0.6, 2.5]))
    rep.notes.append(data["method"])
    rep.notes.extend(data["warnings"])
    return rep


def assessment_summary(db: Session, user: User, a: Assessment) -> Report:
    rep = Report("Assessment Summary", _assessment_meta(db, user, a), landscape=True)
    rep.sections.append(Section("Details", ["Field", "Value"], [
        ["Type", a.assessment_type.replace("_", " ").title()], ["Status", a.status], ["Language", a.language],
        ["Duration", f"{a.duration_minutes} minutes" if a.duration_minutes else "No time limit"],
        ["Items", len(a.items)], ["Total points", a.total_points], ["Passing percentage", _pct(a.passing_percentage)],
        ["Attempts allowed", a.max_attempts], ["Randomized questions", a.randomize_questions],
        ["Randomized options", a.randomize_options],
    ]))
    by_type: dict[str, list[float]] = {}
    by_level: dict[str, int] = {}
    by_comp: dict[str, list[float]] = {}
    rows = []
    for n, aq in enumerate(a.items, 1):
        q = aq.question
        by_type.setdefault(TYPE_LABELS.get(q.question_type, q.question_type), []).append(aq.effective_points)
        by_level[q.cognitive_level or "unspecified"] = by_level.get(q.cognitive_level or "unspecified", 0) + 1
        comp = q.competency.description if q.competency else "Not mapped"
        by_comp.setdefault(comp, []).append(aq.effective_points)
        rows.append([n, TYPE_LABELS.get(q.question_type, q.question_type), q.stem[:150], q.difficulty,
                     q.cognitive_level, comp[:80], aq.effective_points])
    rep.sections.append(Section("Item types", ["Type", "Items", "Points"],
                                [[k, len(v), sum(v)] for k, v in by_type.items()]))
    rep.sections.append(Section("Cognitive levels", ["Level", "Items"],
                                [[k.title(), v] for k, v in by_level.items()]))
    rep.sections.append(Section("Competency coverage", ["Competency", "Items", "Points"],
                                [[k, len(v), sum(v)] for k, v in by_comp.items()], widths=[6, 1, 1]))
    rep.sections.append(Section("Item list", ["#", "Type", "Item", "Difficulty", "Level", "Competency", "Points"], rows,
                                widths=[0.4, 1.2, 5, 0.9, 0.9, 3, 0.6]))
    return rep


def tos_report(db: Session, user: User, bp: AssessmentBlueprint) -> Report:
    school = db.get(School, bp.school_id) if bp.school_id else None
    meta = _header(user, school, **{"Teacher": db.get(User, bp.owner_id).full_name,
                                     "Subject": bp.subject.name if bp.subject else None,
                                     "Grade level": bp.grade_level.name if bp.grade_level else None,
                                     "Examination": bp.title, "Reporting period": _period(bp.school_year, bp.quarter)})
    rep = Report("Table of Specifications", meta, landscape=True)
    rows = []
    for e in bp.entries:
        rows.append([e.competency_text, e.instructional_hours, f"{e.weight_percent:.1f}%", e.total_items,
                     *[getattr(e, lvl) for lvl in LEVELS], e.item_placement or ""])
    totals = {lvl: sum(getattr(e, lvl) for e in bp.entries) for lvl in LEVELS}
    rows.append(["TOTAL", sum(e.instructional_hours for e in bp.entries),
                 f"{sum(e.weight_percent for e in bp.entries):.1f}%", sum(e.total_items for e in bp.entries),
                 *[totals[lvl] for lvl in LEVELS], ""])
    rep.sections.append(Section(
        "Distribution of items",
        ["Learning competency", "Hours", "Weight", "Items", *[lvl.title() for lvl in LEVELS], "Item placement"], rows,
        widths=[5, 0.7, 0.8, 0.7, 0.9, 1, 0.7, 0.8, 0.8, 0.7, 1.4]))
    weights = bp.cognitive_weights or {}
    rep.sections.append(Section("Cognitive level weights (revised Bloom's taxonomy)", ["Level", "Target %", "Items"],
                                [[lvl.title(), weights.get(lvl, 0), totals[lvl]] for lvl in LEVELS]))
    if bp.notes:
        rep.notes.append(bp.notes)
    return rep


def class_performance(db: Session, user: User, cls: SchoolClass) -> Report:
    data = class_analytics(db, cls)
    sm = data["summary"]
    rep = Report("Class Performance Report", _class_meta(db, user, cls), landscape=True)
    rep.sections.append(Section("Summary", ["Measure", "Value"], [
        ["Learners enrolled", sm["enrolled"]], ["Assessments", sm["assessments"]],
        ["Class average", _pct(sm["class_average"])], ["Learners who may need support", sm["learners_needing_support"]],
    ]))
    rep.sections.append(Section("Assessments", ["Assessment", "Quarter", "Submitted", "Completion", "MPS", "Pass rate"],
                                [[r["title"], r["quarter"] or "", f"{r['submitted']}/{r['enrolled']}",
                                  _pct(r["completion_rate"]), _pct(r["mps"]), _pct(r["pass_rate"])]
                                 for r in data["assessments"]], widths=[4, 0.8, 1, 1, 1, 1]))
    rep.sections.append(Section("Learners", ["Learner", "LRN", "Assessments", "Average", "Level", "Competencies below mastery"],
                                [[lr["name"], lr["lrn"], lr["assessments_taken"], _pct(lr["average"]), lr["level"] or "",
                                  len(lr["competency_gaps"])] for lr in sorted(data["learners"], key=lambda x: x["name"])],
                                widths=[3, 1.6, 1, 1, 1.8, 1.6]))
    return rep


def competency_mastery(db: Session, user: User, cls: SchoolClass) -> Report:
    data = class_analytics(db, cls)
    c = data["criteria"]
    rep = Report("Competency Mastery Report", _class_meta(db, user, cls), landscape=True)
    rep.sections.append(Section(
        "Competency mastery",
        ["Code", "Learning competency", "Learners", "Mean %", "Level", "Mastered", "Developing", "Needs support"],
        [[r["code"] or "", r["description"] + (" (illustrative)" if r["is_illustrative"] else ""), r["learners_assessed"],
          _pct(r["mean_percentage"]), r["level"], r["mastered"], r["developing"], r["needs_support"]]
         for r in data["competencies"]], widths=[0.9, 5, 0.8, 0.8, 1.6, 0.8, 0.9, 1]))
    rep.notes.append(f"Mastery levels: Mastered at {c['mastery_threshold']}% or higher; Developing from "
                     f"{c['developing_threshold']}%; otherwise Needs additional support. A competency needs at least "
                     f"{c['min_items_per_competency']} item(s) before it is reported for a learner.")
    return rep


def interventions_report(db: Session, user: User, cls: SchoolClass) -> Report:
    recs = list(db.scalars(select(InterventionRecommendation).where(
        InterventionRecommendation.class_id == cls.id,
        InterventionRecommendation.status.in_(("approved", "completed", "pending_review")))
        .order_by(InterventionRecommendation.rec_type)))
    rep = Report("Intervention Recommendations", _class_meta(db, user, cls), landscape=True)
    rows = []
    for r in map(recommendation_out, recs):
        rows.append([r["student_name"] or "Whole class", r["rec_type"].title(), r["competency"] or "-",
                     r["recommendation"], "; ".join(r["activities"]), r["evidence"],
                     r["status"].replace("_", " ")])
    rep.sections.append(Section("Recommendations",
                                ["Learner", "Type", "Competency", "Recommendation", "Suggested activities", "Evidence", "Status"],
                                rows, widths=[1.6, 1, 2.2, 2.4, 2.6, 2.2, 1]))
    rep.notes.append("Recommendations are evidence-based suggestions for the teacher. Items marked 'pending review' "
                     "have not yet been approved by the teacher.")
    return rep


def learner_report(db: Session, user: User, student: Student, teacher: User | None) -> Report:
    data = learner_analytics(db, student, teacher=teacher)
    school = db.get(School, student.school_id)
    cls = db.scalar(select(SchoolClass).join(Enrollment, Enrollment.class_id == SchoolClass.id)
                    .where(Enrollment.student_id == student.id, Enrollment.status == "active"))
    meta = _header(user, school, **{"Learner": student.full_name, "LRN": student.lrn,
                                     "Grade level": data["student"]["grade_level"],
                                     "Section": cls.section.name if cls else None,
                                     "Teacher": teacher.full_name if teacher else None,
                                     "Reporting period": _period(cls.school_year if cls else None, None)})
    sm = data["summary"]
    rep = Report("Individual Learner Performance Report", meta)
    rep.sections.append(Section("Summary", ["Measure", "Value"], [
        ["Assessments completed", sm["assessments_completed"]], ["Average", _pct(sm["average"])],
        ["Level", sm["level"] or "-"], ["Trend", sm["trend"] or "Not enough data"]]))
    rep.sections.append(Section("Assessment history", ["Date", "Assessment", "Subject", "Score", "Percent", "Remarks"],
                                [[t["date"][:10], t["title"], t["subject"] or "", f"{t['score']}/{t['max_score']}",
                                  _pct(t["percentage"]), "Passed" if t["passed"] else "Not yet passed"]
                                 for t in data["timeline"]], widths=[1, 3, 1.5, 1, 1, 1.3]))
    rep.sections.append(Section("Competency mastery", ["Competency", "Subject", "Items", "Percent", "Level"],
                                [[c["description"], c["subject"], c["items"], _pct(c["percentage"]), c["level"]]
                                 for c in data["competencies"]], widths=[4, 1.4, 0.7, 0.9, 1.6]))
    approved = [r for r in data["recommendations"] if r["status"] in ("approved", "completed")]
    if approved:
        rep.sections.append(Section("Learning recommendations", ["Type", "Recommendation", "Activities"],
                                    [[r["rec_type"].title(), r["recommendation"], "; ".join(r["activities"])]
                                     for r in approved], widths=[1, 3, 4]))
    return rep


def school_summary(db: Session, user: User, school: School) -> Report:
    classes = list(db.scalars(select(SchoolClass).where(SchoolClass.school_id == school.id,
                                                        SchoolClass.is_archived.is_(False))))
    rows = []
    for cls in classes:
        sm = class_analytics(db, cls)["summary"]
        rows.append([cls.section.grade_level.name, cls.section.name, cls.subject.name, cls.teacher.full_name,
                     sm["enrolled"], sm["assessments"], _pct(sm["class_average"]), sm["learners_needing_support"]])
    rows.sort(key=lambda r: (r[0], r[1], r[2]))
    rep = Report("Consolidated School Assessment Report", _header(user, school, **{"Reporting period": "Current school year"}),
                 landscape=True)
    rep.sections.append(Section("Classes", ["Grade", "Section", "Subject", "Teacher", "Learners", "Assessments",
                                            "Average", "May need support"], rows,
                                widths=[1.2, 1.4, 1.8, 2.2, 0.9, 1, 0.9, 1.2]))
    return rep


# ---------------------------------------------------------------- renderers
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(v: Any) -> Any:
    """Neutralize spreadsheet formula injection in text cells."""
    v = _fmt(v)
    if isinstance(v, str) and v.startswith(_FORMULA_START):
        return "'" + v
    return v


def unescape_cell(v: Any) -> Any:
    """Undo safe_cell() when a previously exported CSV is imported again."""
    if isinstance(v, str) and len(v) > 1 and v[0] == "'" and v[1] in "=+-@\t\r":
        return v[1:]
    return v


def unescape_row(row: dict[str, Any]) -> dict[str, Any]:
    return {k: unescape_cell(v) for k, v in row.items()}


def render_csv(rep: Report) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([rep.title])
    for k, v in rep.meta.items():
        w.writerow([k, safe_cell(v)])
    for s in rep.sections:
        w.writerow([])
        w.writerow([s.heading])
        w.writerow(s.columns)
        for r in s.rows:
            w.writerow([safe_cell(c) for c in r])
        if s.note:
            w.writerow([safe_cell(s.note)])
    if rep.notes:
        w.writerow([])
        for n in rep.notes:
            w.writerow(["Note", safe_cell(n)])
    return ("﻿" + buf.getvalue()).encode("utf-8")  # BOM so Excel opens UTF-8 correctly


def render_xlsx(rep: Report) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    wb.remove(wb.active)
    head_fill = PatternFill("solid", fgColor="1E3A8A")
    thin = Side(style="thin", color="CBD5E1")
    used: set[str] = set()
    for s in rep.sections:
        name = re.sub(r"[\[\]:*?/\\]", "", s.heading)[:28] or "Sheet"
        base, i = name, 2
        while name in used:
            name = f"{base[:26]}{i}"
            i += 1
        used.add(name)
        ws = wb.create_sheet(name)
        ws.append([rep.title])
        ws["A1"].font = Font(bold=True, size=14, color="1E3A8A")
        for k, v in rep.meta.items():
            ws.append([k, safe_cell(v)])
            ws.cell(ws.max_row, 1).font = Font(bold=True)
        ws.append([])
        ws.append([s.heading])
        ws.cell(ws.max_row, 1).font = Font(bold=True, size=12)
        ws.append(s.columns)
        header_row = ws.max_row
        for c in range(1, len(s.columns) + 1):
            cell = ws.cell(header_row, c)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = head_fill
            cell.alignment = Alignment(wrap_text=True, vertical="center")
        for r in s.rows:
            ws.append([safe_cell(c) for c in r])
            for c in range(1, len(r) + 1):
                ws.cell(ws.max_row, c).border = Border(top=thin, bottom=thin, left=thin, right=thin)
                ws.cell(ws.max_row, c).alignment = Alignment(wrap_text=True, vertical="top")
        notes = ([s.note] if s.note else []) + rep.notes
        if notes:
            ws.append([])
            for n in notes:
                ws.append([safe_cell(n)])
        for idx, col in enumerate(s.columns, 1):
            longest = max([len(str(col))] + [len(str(r[idx - 1])) for r in s.rows if idx - 1 < len(r)] or [10])
            ws.column_dimensions[get_column_letter(idx)].width = max(10, min(60, longest + 2))
        ws.freeze_panes = ws.cell(header_row + 1, 1)
        ws.print_options.gridLines = False
        ws.page_setup.orientation = "landscape" if rep.landscape else "portrait"
        ws.page_setup.fitToWidth = 1
    if not wb.sheetnames:
        wb.create_sheet("Report").append([rep.title])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def render_pdf(rep: Report) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    pagesize = landscape(A4) if rep.landscape else A4
    out = io.BytesIO()
    doc = SimpleDocTemplate(out, pagesize=pagesize, leftMargin=14 * mm, rightMargin=14 * mm,
                            topMargin=14 * mm, bottomMargin=16 * mm, title=rep.title, author="ASSESSIFY")
    ss = getSampleStyleSheet()
    title = ParagraphStyle("t", parent=ss["Title"], textColor=colors.HexColor("#1E3A8A"), fontSize=16, spaceAfter=6)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], textColor=colors.HexColor("#1E3A8A"), fontSize=11.5,
                        spaceBefore=10, spaceAfter=4)
    cell = ParagraphStyle("c", parent=ss["BodyText"], fontSize=8, leading=10)
    cell_b = ParagraphStyle("cb", parent=cell, fontName="Helvetica-Bold", textColor=colors.white)
    small = ParagraphStyle("s", parent=ss["BodyText"], fontSize=8, leading=10, textColor=colors.HexColor("#475569"))

    def p(v: Any, style=cell) -> Paragraph:
        return Paragraph(escape(str(_fmt(v))), style)

    story: list[Any] = [Paragraph(escape(rep.title), title)]
    meta_items = list(rep.meta.items())
    half = (len(meta_items) + 1) // 2
    meta_rows = []
    for i in range(half):
        left = meta_items[i]
        right = meta_items[i + half] if i + half < len(meta_items) else ("", "")
        meta_rows.append([p(f"{left[0]}:", ParagraphStyle("mk", parent=cell, fontName="Helvetica-Bold")), p(left[1]),
                          p(f"{right[0]}:" if right[0] else "", ParagraphStyle("mk2", parent=cell, fontName="Helvetica-Bold")),
                          p(right[1])])
    width = pagesize[0] - doc.leftMargin - doc.rightMargin
    mt = Table(meta_rows, colWidths=[width * 0.14, width * 0.36, width * 0.14, width * 0.36])
    mt.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
                            ("TOPPADDING", (0, 0), (-1, -1), 1)]))
    story += [mt, Spacer(1, 6)]
    for s in rep.sections:
        story.append(Paragraph(escape(s.heading), h2))
        if not s.rows:
            story.append(Paragraph("No data available.", small))
            continue
        rel = s.widths or [1] * len(s.columns)
        total = sum(rel)
        col_w = [width * r / total for r in rel]
        data = [[p(c, cell_b) for c in s.columns]] + [[p(v) for v in row] for row in s.rows]
        t = Table(data, colWidths=col_w, repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A8A")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F1F5F9")]),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CBD5E1")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story.append(t)
        if s.note:
            story.append(Paragraph(escape(s.note), small))
    if rep.notes:
        story.append(Spacer(1, 8))
        for n in rep.notes:
            story.append(Paragraph("Note: " + escape(n), small))

    def footer(canvas, d) -> None:  # noqa: ANN001
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.HexColor("#64748B"))
        canvas.drawString(d.leftMargin, 9 * mm, f"ASSESSIFY - {rep.title}")
        canvas.drawRightString(pagesize[0] - d.rightMargin, 9 * mm, f"Page {d.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return out.getvalue()


def render(rep: Report, fmt: str) -> bytes:
    return {"pdf": render_pdf, "xlsx": render_xlsx, "csv": render_csv}[fmt](rep)


def filename(rep: Report, fmt: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", rep.title.lower()).strip("-")
    return f"{slug}-{datetime.now(timezone.utc):%Y%m%d}.{fmt}"

