import html
from typing import TYPE_CHECKING
# Use TYPE_CHECKING to avoid circular imports if this were a real package structure
if TYPE_CHECKING:
    from .models import Report
else:
    # Runtime import
    from .models import Report

def render_html(report: Report) -> str:
    """
    Renders a Report object into a self-contained HTML string.
    """
    
    # Helper to safely escape text
    def escape_text(text: str) -> str:
        return html.escape(text)

    # --- HTML Generation ---
    
    # 1. Header and Metadata
    header = f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Moneyleak Financial Report</title>
        <style>
            body {{ font-family: Arial, sans-serif; line-height: 1.6; margin: 20px; background-color: #f4f4f9; color: #333; }}
            .container {{ max-width: 900px; margin: 0 auto; background: #fff; padding: 30px; border-radius: 8px; box-shadow: 0 4px 12px rgba(0,0,0,0.1); }}
            h1 {{ text-align: center; color: #2c3e50; margin-bottom: 10px; }}
            .metadata {{ text-align: center; margin-bottom: 30px; color: #777; font-size: 0.9em; }}
            .leak-figure {{ text-align: center; margin: 40px 0; padding: 20px; background-color: #ffe0e0; border: 2px solid #e74c3c; border-radius: 10px; }}
            .leak-figure h2 {{ font-size: 3em; color: #e74c3c; margin: 0; }}
            .leak-figure p {{ font-size: 1.2em; color: #555; margin-top: 5px; }}
            .caveats {{ background-color: #fffbe6; border: 1px solid #f1c40f; padding: 15px; border-radius: 5px; margin-bottom: 30px; }}
            .caveats ul {{ list-style: none; padding: 0; }}
            .caveats li {{ margin-bottom: 8px; color: #8a6d3b; }}
            .finding-card {{ border: 1px solid #ddd; padding: 20px; margin-bottom: 20px; border-radius: 6px; background-color: #fafafa; }}
            .finding-header {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 15px; }}
            .finding-type {{ font-weight: bold; font-size: 1.1em; }}
            .confidence-badge {{ padding: 5px 10px; border-radius: 15px; font-weight: bold; color: white; }}
            .confident {{ background-color: #2ecc71; }} /* Green */
            .possible {{ background-color: #95a5a6; }} /* Gray */
            .annual-cost {{ font-size: 1.5em; color: #e74c3c; font-weight: bold; }}
            .evidence-section {{ margin-top: 15px; padding-top: 10px; border-top: 1px dashed #eee; }}
            .evidence-item {{ font-size: 0.9em; padding: 5px 0; border-bottom: 1px dotted #eee; }}
            .evidence-item:last-child {{ border-bottom: none; }}
        </style>
    </head>
    <body>
    <div class="container">
        <h1>💰 Moneyleak Financial Report</h1>
        <div class="metadata">
            <p>Generated At: {report.generated_at}</p>
            <p>Data Range: {report.csv_date_range[0].isoformat()} to {report.csv_date_range[1].isoformat()}</p>
            <p>Total Transactions Analyzed: {report.csv_row_count}</p>
            <p>Formats Detected: {', '.join(report.formats_detected)}</p>
        </div>
    """

    # 2. Total Leak Figure
    leak_figure = f"""
    <div class="leak-figure">
        <h2>{report.total_annual_leak} {report.currency} / year</h2>
        <p>Estimated total annual leakage based on detected recurring charges.</p>
    </div>
    """

    # 3. Caveats Box
    caveats_list = "".join([f"<li>{escape_text(c)}</li>" for c in report.caveats])
    caveats_box = f"""
    <div class="caveats">
        <h3>⚠️ Important Caveats & Disclaimers</h3>
        <ul>{caveats_list}</ul>
    </div>
    """

    # 4. Findings Cards
    finding_cards = []
    for finding in report.findings:
        
        # Determine confidence badge class
        # orchestrator fix: finding.confidence is a Confidence enum member, not
        # a string -- the original comparison to the string "confident" was
        # always False, so every finding rendered as "possible" regardless of
        # actual confidence, directly undermining the spec's confident-vs-possible
        # honesty requirement (see QUALITY-LOG.md).
        confidence_class = finding.confidence.value
        
        # Build evidence list HTML
        evidence_html = ""
        for txn in finding.evidence:
            # Note: We assume the Transaction object structure is available here
            evidence_html += f"""
            <div class="evidence-item">
                <strong>{escape_text(txn.description)}</strong> 
                <span style="float: right;">{txn.amount} {report.currency}</span> 
                <br><small>Date: {txn.date.isoformat()} (Line {txn.line_number})</small>
            </div>
            """

        finding_cards.append(f"""
        <div class="finding-card">
            <div class="finding-header">
                <div>
                    <span class="finding-type">{escape_text(finding.finding_type.value)}</span>
                    <p style="margin: 5px 0 0 0;">{escape_text(finding.canonical_merchant)}</p>
                </div>
                <span class="confidence-badge {confidence_class}">
                    {finding.confidence.value.upper()}
                </span>
            </div>
            <p style="font-style: italic; color: #555;">{escape_text(finding.note)}</p>
            <p class="annual-cost">Estimated Annual Cost: {finding.annual_cost} {report.currency}</p>
            
            <div class="evidence-section">
                <h4>🔍 Evidence (Transactions)</h4>
                <div style="max-height: 150px; overflow-y: auto; border: 1px solid #eee; padding: 5px;">
                    {evidence_html}
                </div>
            </div>
        </div>
        """)

    # Combine all parts
    return f"""
    {header}
    {leak_figure}
    {caveats_box}
    <h2>🔎 Detected Leakage Findings ({len(report.findings)})</h2>
    {''.join(finding_cards)}
    <p style="text-align: center; margin-top: 40px; color: #777;">--- End of Report ---</p>
    </div>
    </body>
    </html>
    """
