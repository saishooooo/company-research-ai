"""Report headings, section edits and final Markdown links."""

import re


def normalize_report_headings(report_text):
    """Convert heading aliases and labeled bullets to canonical section titles."""
    heading_aliases = {
        "会社の事業": "会社の事業",
        "代表者": "代表者",
        "主なサービス": "主なサービス",
        "主な事業・サービス": "主なサービス",
        "顧客・対象市場": "顧客・対象市場",
        "新規事業・最近の動き": "新規事業・最近の動き",
        "企業規模・事業特性": "企業規模・導入実績・事業特性",
        "企業規模・導入実績・事業特性": "企業規模・導入実績・事業特性",
    }
    for original_heading, normalized_heading in heading_aliases.items():
        report_text = re.sub(
            rf"(?m)^[ \t]*(?:#+[ \t]*)?{re.escape(original_heading)}[ \t]*$",
            f"## {normalized_heading}",
            report_text,
        )

    # Gemini sometimes returns labeled bullets instead of Markdown headings.
    # Normalize that format before checking which claims have evidence.
    allowed_headings = set(heading_aliases.values())
    if not any(
        line.strip().startswith("## ") and line.strip()[3:] in allowed_headings
        for line in report_text.splitlines()
    ):
        section_labels = {
            **heading_aliases,
            "事業内容": "会社の事業",
            "商品・サービス": "主なサービス",
            "顧客・対象市場（推測）": "顧客・対象市場",
        }
        normalized_lines = []
        current_section = None
        seen_sections = set()
        for line in report_text.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            label_line = re.sub(r"^[-*]\s*", "", stripped).strip()
            label_line = label_line.strip("* ")
            matched_label = None
            content = ""
            for label, normalized_heading in section_labels.items():
                label_match = re.match(
                    rf"^{re.escape(label)}\s*[：:]\s*(.*)$",
                    label_line,
                )
                if label_match:
                    matched_label = normalized_heading
                    content = label_match.group(1).strip()
                    break
            if matched_label:
                current_section = matched_label
                if current_section not in seen_sections:
                    normalized_lines.append(f"## {current_section}")
                    seen_sections.add(current_section)
                if content:
                    normalized_lines.append(content)
            elif stripped.startswith("#"):
                continue
            else:
                if current_section is None:
                    current_section = "会社の事業"
                    normalized_lines.append(f"## {current_section}")
                    seen_sections.add(current_section)
                normalized_lines.append(line)
        report_text = "\n".join(normalized_lines)
    return report_text, allowed_headings


class ReportSections:
    """Edit named sections in place while preserving the order of the source report."""

    def __init__(self, text):
        self.text = text

    def _section_bounds(self, title):
        lines = self.text.splitlines()
        start = next(
            (
                index for index, line in enumerate(lines)
                if re.match(rf"^##\s*{re.escape(title)}\s*$", line.strip())
            ),
            None,
        )
        if start is None:
            return lines, None, None
        end = next(
            (
                index for index in range(start + 1, len(lines))
                if lines[index].lstrip().startswith("## ")
            ),
            len(lines),
        )
        return lines, start, end

    def get(self, title):
        lines, start, end = self._section_bounds(title)
        return lines[start + 1:end] if start is not None else []

    def set(self, title, body_lines, insert_before=None):
        lines, start, end = self._section_bounds(title)
        if start is not None:
            lines = lines[:start + 1] + body_lines + lines[end:]
        else:
            insertion = next(
                (
                    index for index, line in enumerate(lines)
                    if insert_before
                    and re.match(rf"^##\s*{re.escape(insert_before)}\s*$", line.strip())
                ),
                len(lines),
            )
            lines = lines[:insertion] + [f"## {title}"] + body_lines + lines[insertion:]
        self.text = "\n".join(lines).strip()

    def has_cited_quote(self, title):
        return any(
            re.search(r"「.*」(?:と記載されています)?\[出典\d+\]", line)
            for line in self.get(title)
        )


def format_report(report_text, source_list):
    """Convert verified page numbers to links and hide empty headings."""
    def link_source(match):
        number = int(match.group(1))
        if 1 <= number <= len(source_list):
            return f"[出典{number}]({source_list[number - 1]})"
        return "[出典不明]"

    report_text = re.sub(r"\[出典(\d+)\](?!\()", link_source, report_text)
    lines = report_text.splitlines()
    visible_lines = []

    for line_index, line in enumerate(lines):
        if line.startswith("## "):
            next_content = next(
                (item.strip() for item in lines[line_index + 1:] if item.strip()),
                "",
            )
            if not next_content or next_content.startswith("## "):
                continue
        visible_lines.append(line)

    return "\n".join(visible_lines).strip()
