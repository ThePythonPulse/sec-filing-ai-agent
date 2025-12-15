#!/usr/bin/env python3
"""
Script to export the Jupyter notebook to HTML.

Usage:
    python scripts/export_html.py

This will:
1. Run the notebook to execute all cells
2. Export to HTML with outputs
"""

import subprocess
import sys
from pathlib import Path


def export_notebook():
    """Export the Jupyter notebook to HTML."""
    project_root = Path(__file__).parent.parent
    notebook_path = project_root / "SEC_Filing_Research_Agent.ipynb"
    output_path = project_root / "SEC_Filing_Research_Agent.html"

    print("=" * 60)
    print("SEC Filing Research Agent - Notebook Export")
    print("=" * 60)
    print()

    if not notebook_path.exists():
        print(f"❌ Notebook not found: {notebook_path}")
        sys.exit(1)

    print(f"📓 Notebook: {notebook_path}")
    print(f"📄 Output: {output_path}")
    print()

    # Method 1: Try nbconvert with execute
    print("Attempting to execute and export notebook...")
    try:
        result = subprocess.run(
            [
                sys.executable, "-m", "jupyter", "nbconvert",
                "--to", "html",
                "--execute",
                "--ExecutePreprocessor.timeout=300",
                "--output", output_path.stem,
                str(notebook_path)
            ],
            capture_output=True,
            text=True,
            cwd=str(project_root)
        )

        if result.returncode == 0:
            print(f"✅ Successfully exported to: {output_path}")
            return True
        else:
            print(f"⚠️ Execute failed, trying without execution...")
            print(f"   Error: {result.stderr[:200] if result.stderr else 'Unknown error'}")
    except Exception as e:
        print(f"⚠️ Error with execute: {e}")

    # Method 2: Try nbconvert without execute
    print("\nExporting without execution...")
    try:
        result = subprocess.run(
            [
                sys.executable, "-m", "jupyter", "nbconvert",
                "--to", "html",
                "--output", output_path.stem,
                str(notebook_path)
            ],
            capture_output=True,
            text=True,
            cwd=str(project_root)
        )

        if result.returncode == 0:
            print(f"✅ Exported (without execution) to: {output_path}")
            print("   Note: Run the notebook manually to see outputs.")
            return True
        else:
            print(f"❌ Export failed: {result.stderr}")
    except Exception as e:
        print(f"❌ Error: {e}")

    # Method 3: Manual HTML generation
    print("\nFalling back to manual HTML generation...")
    try:
        import json

        with open(notebook_path, 'r', encoding='utf-8') as f:
            notebook = json.load(f)

        html_content = generate_html_from_notebook(notebook)

        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(html_content)

        print(f"✅ Generated HTML manually: {output_path}")
        return True

    except Exception as e:
        print(f"❌ Manual generation failed: {e}")
        return False


def generate_html_from_notebook(notebook: dict) -> str:
    """Generate HTML from notebook JSON."""
    cells_html = []

    for cell in notebook.get('cells', []):
        cell_type = cell.get('cell_type', '')
        source = ''.join(cell.get('source', []))

        if cell_type == 'markdown':
            # Convert markdown to HTML (basic conversion)
            html = markdown_to_html(source)
            cells_html.append(f'<div class="cell markdown-cell">{html}</div>')

        elif cell_type == 'code':
            # Code cell
            code_html = f'<pre class="code-input"><code>{escape_html(source)}</code></pre>'

            # Add outputs if present
            outputs_html = ''
            for output in cell.get('outputs', []):
                output_type = output.get('output_type', '')

                if output_type == 'stream':
                    text = ''.join(output.get('text', []))
                    outputs_html += f'<pre class="output-stream">{escape_html(text)}</pre>'

                elif output_type == 'execute_result':
                    data = output.get('data', {})
                    if 'text/html' in data:
                        outputs_html += ''.join(data['text/html'])
                    elif 'text/plain' in data:
                        text = ''.join(data['text/plain'])
                        outputs_html += f'<pre class="output-result">{escape_html(text)}</pre>'

            cells_html.append(f'''
                <div class="cell code-cell">
                    {code_html}
                    <div class="cell-output">{outputs_html}</div>
                </div>
            ''')

    # Build full HTML document
    html = f'''<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>SEC Filing Research Agent</title>
    <style>
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, sans-serif;
            max-width: 1000px;
            margin: 0 auto;
            padding: 20px;
            line-height: 1.6;
            color: #333;
        }}
        .cell {{
            margin: 20px 0;
            padding: 15px;
            border-radius: 8px;
        }}
        .markdown-cell {{
            background: #fff;
        }}
        .code-cell {{
            background: #f8f9fa;
            border: 1px solid #e9ecef;
        }}
        .code-input {{
            background: #282c34;
            color: #abb2bf;
            padding: 15px;
            border-radius: 5px;
            overflow-x: auto;
            font-family: 'Monaco', 'Menlo', 'Ubuntu Mono', monospace;
            font-size: 13px;
        }}
        .cell-output {{
            margin-top: 10px;
        }}
        .output-stream, .output-result {{
            background: #fff;
            border: 1px solid #ddd;
            padding: 10px;
            border-radius: 5px;
            font-family: monospace;
            font-size: 13px;
            overflow-x: auto;
        }}
        h1 {{ color: #2c3e50; border-bottom: 2px solid #3498db; padding-bottom: 10px; }}
        h2 {{ color: #34495e; margin-top: 30px; }}
        h3 {{ color: #7f8c8d; }}
        table {{
            border-collapse: collapse;
            width: 100%;
            margin: 15px 0;
        }}
        th, td {{
            border: 1px solid #ddd;
            padding: 10px;
            text-align: left;
        }}
        th {{
            background: #f4f4f4;
            font-weight: 600;
        }}
        tr:nth-child(even) {{
            background: #fafafa;
        }}
        code {{
            background: #f4f4f4;
            padding: 2px 6px;
            border-radius: 3px;
            font-family: monospace;
        }}
        pre code {{
            background: none;
            padding: 0;
        }}
        blockquote {{
            border-left: 4px solid #3498db;
            margin: 15px 0;
            padding: 10px 20px;
            background: #f9f9f9;
        }}
    </style>
</head>
<body>
    {''.join(cells_html)}
</body>
</html>'''

    return html


def escape_html(text: str) -> str:
    """Escape HTML special characters."""
    return (text
        .replace('&', '&amp;')
        .replace('<', '&lt;')
        .replace('>', '&gt;')
        .replace('"', '&quot;')
        .replace("'", '&#39;'))


def markdown_to_html(md: str) -> str:
    """Basic markdown to HTML conversion."""
    import re

    html = md

    # Headers
    html = re.sub(r'^### (.+)$', r'<h3>\1</h3>', html, flags=re.MULTILINE)
    html = re.sub(r'^## (.+)$', r'<h2>\1</h2>', html, flags=re.MULTILINE)
    html = re.sub(r'^# (.+)$', r'<h1>\1</h1>', html, flags=re.MULTILINE)

    # Bold and italic
    html = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', html)
    html = re.sub(r'\*(.+?)\*', r'<em>\1</em>', html)

    # Code blocks
    html = re.sub(r'```(\w*)\n(.*?)```', r'<pre><code>\2</code></pre>', html, flags=re.DOTALL)

    # Inline code
    html = re.sub(r'`([^`]+)`', r'<code>\1</code>', html)

    # Links
    html = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'<a href="\2">\1</a>', html)

    # Tables (basic)
    lines = html.split('\n')
    in_table = False
    new_lines = []

    for line in lines:
        if '|' in line and not line.strip().startswith('```'):
            if not in_table:
                new_lines.append('<table>')
                in_table = True

            if re.match(r'^[\s|:-]+$', line):
                continue  # Skip separator line

            cells = [c.strip() for c in line.split('|')[1:-1]]
            if cells:
                tag = 'th' if not any('<tr>' in l for l in new_lines[-3:]) else 'td'
                row = '<tr>' + ''.join(f'<{tag}>{c}</{tag}>' for c in cells) + '</tr>'
                new_lines.append(row)
        else:
            if in_table:
                new_lines.append('</table>')
                in_table = False
            new_lines.append(line)

    if in_table:
        new_lines.append('</table>')

    html = '\n'.join(new_lines)

    # Paragraphs (basic)
    html = re.sub(r'\n\n+', '</p><p>', html)
    html = f'<p>{html}</p>'
    html = re.sub(r'<p>\s*</p>', '', html)
    html = re.sub(r'<p>(\s*<[hH])', r'\1', html)
    html = re.sub(r'(</[hH]\d>)\s*</p>', r'\1', html)

    return html


if __name__ == '__main__':
    success = export_notebook()
    sys.exit(0 if success else 1)
