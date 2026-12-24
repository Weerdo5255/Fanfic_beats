"""The comparison report (REPORT.md): numbers, sentences, tables, graphs and the HTML, Markdown and ZIP files."""
from .data import build_report_data
from .render import build_report_html, build_report_md, build_report_zip

__all__ = ['build_report_data', 'build_report_html', 'build_report_md', 'build_report_zip']
